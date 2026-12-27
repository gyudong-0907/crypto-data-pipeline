"""Daily traded volume of every derivative product -> market.db
 option_daily : each Deribit option contract, added up from its trades
 perp_daily   : each perpetual on Binance and Bybit
usage: python products.py [start YYYY-MM-DD] [end YYYY-MM-DD]   (default: 2026-11-01 .. yesterday UTC; days already stored are skipped)"""
import sys,time,threading,requests
from datetime import datetime,timezone,timedelta
from concurrent.futures import ThreadPoolExecutor
import db
D=86400000
SCHEMA='''CREATE TABLE IF NOT EXISTS option_daily(date TEXT,exchange TEXT,instrument TEXT,underlying TEXT,settle TEXT,expiry TEXT,strike REAL,type TEXT,trades INTEGER,amount REAL,notional_usd REAL,premium_usd REAL,buy_notional_usd REAL,block_notional_usd REAL,avg_iv REAL,PRIMARY KEY(exchange,instrument,date)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_option_daily ON option_daily(date);
CREATE TABLE IF NOT EXISTS perp_daily(date TEXT,exchange TEXT,symbol TEXT,category TEXT,close REAL,volume_usd REAL,PRIMARY KEY(exchange,symbol,date)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_perp_daily ON perp_daily(date);
CREATE TABLE IF NOT EXISTS product_days(date TEXT,source TEXT,rows INTEGER,saved_at TEXT,PRIMARY KEY(source,date)) WITHOUT ROWID;
DROP VIEW IF EXISTS top_options;
CREATE VIEW top_options AS SELECT date,rank() OVER(PARTITION BY date ORDER BY notional_usd DESC) rank,instrument,underlying,settle,CAST(julianday(expiry)-julianday(date) AS INTEGER) days_to_expiry,strike,type,trades,round(notional_usd/1e6,1) notional_musd,round(premium_usd/1e6,2) premium_musd,round(100*block_notional_usd/notional_usd) block_pct,round(avg_iv,1) avg_iv FROM option_daily;
DROP VIEW IF EXISTS top_perps;
CREATE VIEW top_perps AS SELECT date,exchange,rank() OVER(PARTITION BY date,exchange ORDER BY volume_usd DESC) rank,symbol,category,round(volume_usd/1e6,1) volume_musd,close FROM perp_daily;'''
loc=threading.local();lock=threading.Lock();slot=[0.]
def pace(gap=.07):
    """at most one call per `gap` seconds over all threads"""
    with lock:
        w=max(slot[0]-time.time(),0);slot[0]=max(slot[0],time.time())+gap
    time.sleep(w)
def get(u,**p):
    if not hasattr(loc,'s'):loc.s=requests.Session()
    for k in range(7):
        try:
            r=loc.s.get(u,params=p,timeout=30)
            if r.status_code==200:
                j=r.json();e=j.get('retCode',0) if isinstance(j,dict) else 0
                if not e:return j
                if e!=10006:raise RuntimeError(f'{u} {p} -> {e} {j.get("retMsg")}')
                time.sleep(3);continue   # Bybit rate limit
            if r.status_code==400 and '-1122' in r.text:return []   # Binance: symbol not open for trading (no bars)
        except requests.RequestException:pass
        time.sleep(min(1.5*2**k,20))
    raise RuntimeError(f'failed {u} {p}')
ms=lambda d:int(datetime.strptime(d,'%Y-%m-%d').replace(tzinfo=timezone.utc).timestamp()*1000)
def trades(cur,s,e):
    """all option trades with s<=timestamp<e"""
    seen={};end=e-1
    while True:
        r=get('https://history.deribit.com/api/v2/public/get_last_trades_by_currency_and_time',currency=cur,kind='option',start_timestamp=s,end_timestamp=end,count=1000,sorting='desc')['result'];n=len(seen)
        for t in r['trades']:seen[t['trade_id']]=t
        if not r['has_more']:return list(seen.values())
        if len(seen)==n:raise RuntimeError(f'paging stuck {cur} {end}')
        end=r['trades'][-1]['timestamp']
def option_day(pool,d):
    s=ms(d);H=D//6;f=[pool.submit(trades,c,s+i*H,s+(i+1)*H) for c in('BTC','ETH','USDC') for i in range(6)];A={}
    for t in(t for x in f for t in x.result()):
        n=t['instrument_name'];p=n.split('-');lin='_' in p[0]
        o=A.setdefault(n,[0,0.,0.,0.,0.,0.,0.]);ntl=t['amount']*t['index_price'];o[0]+=1;o[1]+=t['amount'];o[2]+=ntl
        o[3]+=t['amount']*t['price']*(1 if lin else t['index_price']);o[4]+=ntl*(t['direction']=='buy');o[5]+=ntl*bool(t.get('block_trade_id'));o[6]+=ntl*(t.get('iv') or 0)
    rows=[]
    for n,o in A.items():
        p=n.split('-');u,_,q=p[0].partition('_');rows.append((d,'deribit',n,u,q or u,datetime.strptime(p[1],'%d%b%y').strftime('%Y-%m-%d'),float(p[2].replace('d','.')),p[3],o[0],o[1],o[2],o[3],o[4],o[5],o[6]/o[2] if o[2] else None))
    return rows
def perps(pool,a,b):
    s,e=ms(a),ms(b)+D-1;R=[]
    I=[x for x in get('https://fapi.binance.com/fapi/v1/exchangeInfo')['symbols'] if 'PERPETUAL' in x['contractType']]
    def bn(x):
        q=1 if x['quoteAsset'] in('USDT','USDC','USD1','U') else None
        if not q:return []
        return [(datetime.fromtimestamp(k[0]/1000,timezone.utc).strftime('%Y-%m-%d'),'binance',x['symbol'],x.get('underlyingType'),float(k[4]),float(k[7])) for k in get('https://fapi.binance.com/fapi/v1/klines',symbol=x['symbol'],interval='1d',startTime=s,endTime=e,limit=400) if float(k[7])>0]
    J=[];c=''
    while True:
        r=get('https://api.bybit.com/v5/market/instruments-info',category='linear',limit=1000,cursor=c)['result'];J+=[x for x in r['list'] if x['contractType']=='LinearPerpetual'];c=r['nextPageCursor']
        if not c:break
    def bb(x):
        pace();return [(datetime.fromtimestamp(int(k[0])/1000,timezone.utc).strftime('%Y-%m-%d'),'bybit',x['symbol'],x.get('symbolType') or None,float(k[4]),float(k[6])) for k in get('https://api.bybit.com/v5/market/kline',category='linear',symbol=x['symbol'],interval='D',start=s,end=e,limit=400)['result']['list'] if float(k[6])>0]
    for x in list(pool.map(bn,I))+list(pool.map(bb,J)):R+=x
    return R
def main():
    y=(datetime.now(timezone.utc)-timedelta(days=1)).strftime('%Y-%m-%d');a=sys.argv[1] if len(sys.argv)>1 else '2026-11-01';b=min(sys.argv[2] if len(sys.argv)>2 else y,y)
    days=[(datetime.strptime(a,'%Y-%m-%d')+timedelta(days=i)).strftime('%Y-%m-%d') for i in range((ms(b)-ms(a))//D+1)];c=db.connect();c.executescript(SCHEMA);t=time.time()
    done=lambda s:{r[0] for r in c.execute('SELECT date FROM product_days WHERE source=?',(s,))}
    with ThreadPoolExecutor(6) as p:
        m=[d for d in days if d not in done('perps')]
        if m:
            R=[r for r in perps(p,m[0],m[-1]) if r[0] in m]
            with c:
                db.put(c,'perp_daily',R)
                for d in m:c.execute('INSERT OR REPLACE INTO product_days VALUES(?,?,?,?)',(d,'perps',sum(r[0]==d for r in R),db.now()))
            print('perps',len(R),'rows',round(time.time()-t),'s',flush=True)
        for d in[d for d in days if d not in done('deribit_options')][::-1]:
            R=option_day(p,d)
            with c:db.put(c,'option_daily',R);c.execute('INSERT OR REPLACE INTO product_days VALUES(?,?,?,?)',(d,'deribit_options',len(R),db.now()))
            print(d,'contracts',len(R),'trades',sum(r[8] for r in R),'notional $M',round(sum(r[10] for r in R)/1e6),round(time.time()-t),'s',flush=True)
if __name__=='__main__':main()
