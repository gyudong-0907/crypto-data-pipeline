"""Collect one UTC day of BTC/ETH derivatives data into market.db (open interest, liquidations, basis, 1-minute price, option open interest by strike).
usage: python deriv.py [YYYY-MM-DD]     default: yesterday (UTC). Run options.py and products.py first."""
import requests,sys,time,db
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
D=86400;ds=lambda t:datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m-%d')
SCHEMA='''CREATE TABLE IF NOT EXISTS option_oi(ts INTEGER,exchange TEXT,instrument TEXT,underlying TEXT,settle TEXT,expiry TEXT,strike REAL,type TEXT,open_interest REAL,index_price REAL,PRIMARY KEY(exchange,ts,instrument)) WITHOUT ROWID;
DROP VIEW IF EXISTS oi_by_strike;
CREATE VIEW oi_by_strike AS SELECT datetime(ts,'unixepoch') snapshot_utc,underlying,strike,sum(open_interest*(type='C')) call_oi,sum(open_interest*(type='P')) put_oi,round(100*sum(open_interest)/sum(sum(open_interest)) OVER(PARTITION BY ts,underlying),2) share_pct FROM option_oi GROUP BY ts,underlying,strike;'''
def get(u,**p):
    for a in range(4):
        r=requests.get(u,params=p,timeout=25)
        if r.status_code==429:time.sleep(2*(a+1));continue
        r.raise_for_status();return r.json()
    raise RuntimeError('rate limited '+u)
def futures(c,S):
    E=S+D;s=c+'USDT';F='https://fapi.binance.com/futures/data/';M=[];Q=[]
    px={}
    for x in get(F+'openInterestHist',symbol=s,period='1d',limit=30):
        t=x['timestamp']//1000-D
        if t<=S:
            v=float(x['sumOpenInterestValue']);px[t]=v/float(x['sumOpenInterest']);M+=[(ds(t),'open_interest_usd',c,'binance',v),(ds(t),'circulating_supply',c,'binance',float(x['CMCCirculatingSupply']))]
    for x in get('https://api.bybit.com/v5/market/open-interest',category='linear',symbol=s,intervalTime='1d',limit=40)['result']['list']:
        t=int(x['timestamp'])//1000-D
        if t<=S:
            M.append((ds(t),'open_interest_base',c,'bybit',float(x['singleOpenInterest'])))
            if t in px:M.append((ds(t),'open_interest_usd',c,'bybit',float(x['singleOpenInterest'])*px[t]))
    for x in get('https://www.okx.com/api/v5/rubik/stat/contracts/open-interest-history',instId=c+'-USDT-SWAP',period='1Dutc',limit=40)['data']:
        if int(x[0])//1000<=S:M.append((ds(int(x[0])//1000),'open_interest_usd',c,'okx',float(x[3])))
    b={x['timestamp']//1000-D:x for x in get(F+'basis',pair=s,contractType='PERPETUAL',period='1d',limit=40)}
    # the daily row for the newest day can be missing: take the hourly value stamped exactly at the day end
    b.update({E-D:x for x in get(F+'basis',pair=s,contractType='PERPETUAL',period='1h',startTime=(E-3600)*1000,endTime=E*1000,limit=5) if x['timestamp']==E*1000})
    M+=[(ds(t),'perp_basis_pct',c,'binance',(float(x['futuresPrice'])/float(x['indexPrice'])-1)*100) for t,x in b.items() if t<=S]
    for k in(0,1):Q+=[(x['time'],'gate',c,float(x['long_liq_usd_new']),float(x['short_liq_usd_new']),float(x['open_interest_usd'])) for x in get(f'https://api.gateio.ws/api/v4/futures/usdt/contract_stats',contract=c+'_USDT',interval='1h',**{'from':E-(k+1)*16*D},limit=400) if x['time']<E]
    return M,Q
def minutes(c,S):
    return [(k[0]//1000,'binance','spot',c,'1m',*map(float,k[1:6]),float(k[7])) for i in range(2) for k in get('https://api.binance.com/api/v3/klines',symbol=c+'USDT',interval='1m',startTime=(S+i*43200)*1000,limit=720)]
def oi():
    """live snapshot: past open interest by strike is not published, so run this soon after 00:00 UTC"""
    o=[]
    for cur in('BTC','ETH','USDC'):
        for q in get('https://www.deribit.com/api/v2/public/get_book_summary_by_currency',currency=cur,kind='option')['result']:
            p=q['instrument_name'].split('-');u,_,s=p[0].partition('_')
            if u in('BTC','ETH'):o.append([q['creation_timestamp']//1000,'deribit',q['instrument_name'],u,s or u,datetime.strptime(p[1],'%d%b%y').strftime('%Y-%m-%d'),float(p[2].replace('d','.')),p[3],q['open_interest'],q['estimated_delivery_price']])
    t=max(x[0] for x in o)
    for x in o:x[0]=t
    return o
def main(day=None):
    day=day or ds(time.time()-D);S=int(datetime.strptime(day,'%Y-%m-%d').replace(tzinfo=timezone.utc).timestamp())
    if S+D>time.time():raise SystemExit(f'{day} UTC is not over yet')
    c=db.connect();c.executescript(SCHEMA)
    with ThreadPoolExecutor(6) as x:
        f=[x.submit(futures,k,S) for k in('BTC','ETH')];m=[x.submit(minutes,k,S) for k in('BTC','ETH')];o=x.submit(oi);dp=x.submit(get,'https://www.deribit.com/api/v2/public/get_delivery_prices',index_name='btc_usd',count=60);de=x.submit(get,'https://www.deribit.com/api/v2/public/get_delivery_prices',index_name='eth_usd',count=60)
        M=[];n=0
        for a in f:p,q=a.result();M+=p;n+=db.put(c,'liquidations',q)
        for a in m:n+=db.put(c,'ohlcv',a.result())
        for a,k in((dp,'BTC'),(de,'ETH')):M+=[(r['date'],'delivery_price',k,'deribit',r['delivery_price']) for r in a.result()['result']['data']]
        z=o.result();db.put(c,'option_oi',z)
    # option totals (coin-settled) from the stored trades, same definition as the daily brief
    for r in c.execute("SELECT date,underlying,sum(notional_usd),sum(amount*(type='C')),sum(amount*(type='P')) FROM option_daily WHERE underlying=settle AND date<=? GROUP BY 1,2",(day,)):M+=[(r[0],k,r[1],'deribit',v) for k,v in zip(('option_volume_usd','option_call_volume','option_put_volume'),r[2:])]
    k=db.put_metrics(c,M);db.put(c,'catalog',[('circulating_supply','유통량 (Binance 제공 CMC 값)','코인 수량',0,''),('delivery_price','Deribit 옵션 일일 정산가, 08:00 UTC','USD',0,'')])
    c.execute('INSERT INTO runs VALUES(?,?,?,?)',(db.now(),'deriv.py',day,f'{k} metric rows'));c.commit();print(day,'metrics',k,'rows',n,'option OI rows',len(z),'at',datetime.fromtimestamp(z[0][0],timezone.utc))
if __name__=='__main__':main(*sys.argv[1:2])
