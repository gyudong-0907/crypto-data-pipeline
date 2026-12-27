"""Update daily price and funding history. Safe to rerun.
python backfill.py            only days missing since the last run (re-reads the last 3 days)
python backfill.py --full     everything from the beginning
Optional: --db other.db"""
import requests,time,threading,sys,db
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
H={'User-Agent':'Mozilla/5.0'};T0=int(time.time())//86400*86400
lk=threading.Lock();last=[0]
def get(u,gap=0):
    if gap:
        with lk:time.sleep(max(0,last[0]+gap-time.time()));last[0]=time.time()
    for a in range(5):
        r=requests.get(u,timeout=25,headers=H)
        if r.status_code in(429,418):time.sleep(3*(a+1));continue
        r.raise_for_status();return r.json()
    raise RuntimeError('rate limited '+u[:60])
C=('BTC','ETH','SOL','XRP')
FULL='--full' in sys.argv;DB=sys.argv[sys.argv.index('--db')+1] if '--db' in sys.argv else 'market.db';LAST={}
def since(key,default):
    """epoch seconds to start from"""
    return default if FULL or key not in LAST else max(default,LAST[key]-3*86400)
def klines(c,mk):
    b='https://api.binance.com/api/v3' if mk=='spot' else 'https://fapi.binance.com/fapi/v1';s=since(('binance',mk,c),1483228800)*1000;o=[]
    while True:
        r=get(f'{b}/klines?symbol={c}USDT&interval=1d&startTime={s}&limit=1000');o+=r
        if len(r)<1000:break
        s=r[-1][0]+1
    return 'ohlcv',[(k[0]//1000,'binance',mk,c,'1d',*map(float,k[1:6]),float(k[7])) for k in o if k[0]//1000<T0]
def fbin(c):
    s=since(('binance',c),1546300800)*1000;o=[]
    while True:
        r=get(f'https://fapi.binance.com/fapi/v1/fundingRate?symbol={c}USDT&startTime={s}&limit=1000');o+=r
        if len(r)<1000:break
        s=r[-1]['fundingTime']+1
    return 'funding',[(round(x['fundingTime']/1000/60)*60,'binance',c,float(x['fundingRate'])) for x in o]
def fbyb(c,w0,w1):
    o=[];e=w1*1000-1
    while True:
        r=get(f'https://api.bybit.com/v5/market/funding/history?category=linear&symbol={c}USDT&limit=200&startTime={w0*1000}&endTime={e}')['result']['list'];o+=r
        if len(r)<200:break
        e=int(r[-1]['fundingRateTimestamp'])-1
    return 'funding',[(int(x['fundingRateTimestamp'])//1000,'bybit',c,float(x['fundingRate'])) for x in o]
def fokx(c):
    o=[];a='';lo=since(('okx',c),0)*1000
    while True:
        r=get(f'https://www.okx.com/api/v5/public/funding-rate-history?instId={c}-USDT-SWAP&limit=100{a}')['data'];o+=r
        if not r or int(r[-1]['fundingTime'])<lo:break
        a='&after='+r[-1]['fundingTime']
    return 'funding',[(int(x['fundingTime'])//1000,'okx',c,float(x['realizedRate'] or x['fundingRate'])) for x in o]
def upb(c):
    o=[];to='';lo=since(('upbit','spot',c),0)
    f=lambda x:int(datetime.fromisoformat(x+'+00:00').timestamp())
    while True:
        r=get(f'https://api.upbit.com/v1/candles/days?market=KRW-{c}&count=200{to}',.13);o+=r
        if len(r)<200 or f(r[-1]['candle_date_time_utc'])<lo:break
        to='&to='+r[-1]['candle_date_time_utc']+'Z'
    return 'ohlcv',[(f(k['candle_date_time_utc']),'upbit','spot',c,'1d',k['opening_price'],k['high_price'],k['low_price'],k['trade_price'],k['candle_acc_trade_volume'],k['candle_acc_trade_price']) for k in o if f(k['candle_date_time_utc'])<T0]
def krw():
    u='https://query1.finance.yahoo.com/v8/finance/chart/KRW=X?'
    a=get(f"{u}period1={since('fx',1483228800)-5*86400}&period2={int(time.time())}&interval=1d")['chart']['result'][0];b=get(u+'range=730d&interval=60m')['chart']['result'][0]
    lo=datetime.fromtimestamp(since('fx',1483228800),timezone.utc).strftime('%Y-%m-%d');hi=datetime.fromtimestamp(T0,timezone.utc).strftime('%Y-%m-%d')
    return 'fx',[(d,'fx_close','USD/KRW','yahoo',v) for d,v in sorted(db.fx_close(a,b).items()) if lo<=d<hi]
def jobs():
    J=[(klines,c,k) for c in C for k in('spot','perp')]+[(f,c) for f in(fbin,fokx,upb) for c in C]+[(krw,)]
    now=int(time.time())+1
    for c in C:
        w=since(('bybit',c),1577836800)
        while w<now:J.append((fbyb,c,w,min(w+60*86400,now)));w+=60*86400
    return J
def run(j):
    t=time.time()
    try:a,b=j[0](*j[1:]);return j,a,b,time.time()-t
    except Exception as e:return j,'ERR',repr(e)[:150],time.time()-t
if __name__=='__main__':
    c=db.connect(DB);t=time.time();bad=0;tot={}
    for a,b,d,x in c.execute("SELECT exchange,market,symbol,max(ts) FROM ohlcv WHERE interval='1d' GROUP BY 1,2,3"):LAST[a,b,d]=x
    for a,b,x in c.execute('SELECT exchange,symbol,max(ts) FROM funding GROUP BY 1,2'):LAST[a,b]=x
    x=c.execute("SELECT max(date) FROM metrics WHERE metric='fx_close' AND asset='USD/KRW'").fetchone()[0]
    if x:LAST['fx']=int(datetime.fromisoformat(x+'T00:00:00+00:00').timestamp())
    with ThreadPoolExecutor(8) as x:
        for j,a,b,s in x.map(run,jobs()):
            if a=='ERR':print('FAILED',j[0].__name__,j[1:],b);bad+=1;continue
            n=db.put_metrics(c,b) if a=='fx' else db.put(c,a,b);k=(j[0].__name__,j[1] if len(j)>1 else '',j[2] if j[0] is klines else '');tot[k]=tot.get(k,0)+n
    c.execute('INSERT INTO runs VALUES(?,?,?,?)',(db.now(),'backfill.py',None,('full' if FULL else 'update')+f', {bad} failed'));c.commit();print(f'{time.time()-t:.0f}s')
    for k,n in tot.items():print(*k,n)
    sys.exit(1 if bad else 0)
