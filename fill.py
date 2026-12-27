"""History that deriv.py cannot reach (its sources keep about 30 days), plus daily spot volume of 9 exchanges -> market.db. Safe to rerun.
usage: python fill.py                 spot volume of the last 10 days
       python fill.py 2026-11-01      also open interest, basis and liquidations: only days missing since that date"""
import requests,sys,time,io,csv,zipfile,db
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
D=86400;COINS=('BTC','ETH','SOL','XRP')
day=lambda t:datetime.fromtimestamp(int(t),timezone.utc).strftime('%Y-%m-%d')
sec=lambda d:int(datetime.strptime(d,'%Y-%m-%d').replace(tzinfo=timezone.utc).timestamp())
T0=int(time.time())//D*D
def get(u,raw=False,**p):
    for a in range(5):
        try:r=requests.get(u,params=p,timeout=30)
        except requests.RequestException as e:err=e;time.sleep(1+a);continue
        if r.status_code in(429,418) or r.status_code>=500:err=r.status_code;time.sleep(2*(a+1));continue
        r.raise_for_status()
        if raw:return r.content
        j=r.json()
        if isinstance(j,dict) and j.get('retCode') not in(None,0):err=j.get('retMsg');time.sleep(2*(a+1));continue
        return j
    raise RuntimeError(f'{u[:80]} failed: {err}')
def volume(c,x,n):
    """{day start: traded amount in coins}, last n finished UTC days"""
    s=T0-n*D
    if x=='binance':o={k[0]//1000:float(k[5]) for k in get('https://api.binance.com/api/v3/klines',symbol=c+'USDT',interval='1d',startTime=s*1000,limit=1000)}
    elif x=='bybit':o={int(k[0])//1000:float(k[5]) for k in get('https://api.bybit.com/v5/market/kline',category='spot',symbol=c+'USDT',interval='D',limit=min(n+2,1000))['result']['list']}
    elif x=='okx':o={int(k[0])//1000:float(k[5]) for k in get('https://www.okx.com/api/v5/market/candles',instId=c+'-USDT',bar='1Dutc',limit=min(n+2,300))['data']}
    elif x=='coinbase':o={k[0]:k[5] for k in get(f'https://api.exchange.coinbase.com/products/{c}-USD/candles',granularity=D)}
    elif x=='kraken':o={k[0]:float(k[6]) for q,v in get('https://api.kraken.com/0/public/OHLC',pair=('XBT' if c=='BTC' else c)+'USD',interval=1440)['result'].items() if q!='last' for k in v}
    elif x=='kucoin':o={int(k[0]):float(k[5]) for k in get('https://api.kucoin.com/api/v1/market/candles',type='1day',symbol=c+'-USDT',startAt=s,endAt=T0)['data']}
    elif x=='gate':o={int(k[0]):float(k[6]) for k in get('https://api.gateio.ws/api/v4/spot/candlesticks',currency_pair=c+'_USDT',interval='1d',limit=min(n+2,1000))}
    elif x=='htx':   # its daily bar starts at 16:00 UTC: add up the hours, keep only days with all 24
        h={}
        for k in get('https://api.huobi.pro/market/history/kline',period='60min',size=min((n+2)*24,2000),symbol=c.lower()+'usdt')['data']:h.setdefault(k['id']//D*D,[]).append(k['amount'])
        o={t:sum(v) for t,v in h.items() if len(v)==24}
    else:o={int(datetime.fromisoformat(k['candle_date_time_utc']+'+00:00').timestamp()):k['candle_acc_trade_volume'] for k in get('https://api.upbit.com/v1/candles/days',market='KRW-'+c,count=min(n+2,200))}
    return [(day(t),'exchange_volume_base',c,x,v) for t,v in o.items() if s<=t<T0]
EX=('binance','bybit','okx','coinbase','kraken','kucoin','gate','htx','upbit')
def oi_archive(c,d):
    """Binance 5-minute open interest archive -> value at the end of day d (the row stamped 00:00 of the next day)"""
    for f in(d,day(sec(d)+D)):
        z=zipfile.ZipFile(io.BytesIO(get(f'https://data.binance.vision/data/futures/um/daily/metrics/{c}USDT/{c}USDT-metrics-{f}.zip',raw=True)))
        for r in csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]),'utf-8')):
            if r['create_time']==day(sec(d)+D)+' 00:00:00':return float(r['sum_open_interest']),float(r['sum_open_interest_value'])
    raise RuntimeError(f'{c} {d}: no end-of-day row in the Binance archive')
def basis(c,d):
    """perpetual last price against the index price in the last minute of day d"""
    e=(sec(d)+D-60)*1000;F='https://fapi.binance.com/fapi/v1/'
    a=get(F+'klines',symbol=c+'USDT',interval='1m',startTime=e,limit=1)[0];b=get(F+'indexPriceKlines',pair=c+'USDT',interval='1m',startTime=e,limit=1)[0]
    if a[0]!=e or b[0]!=e:raise RuntimeError(f'{c} {d}: last minute missing')
    return (float(a[4])/float(b[4])-1)*100
def bybit_oi(c,a,b):return {day(int(x['timestamp'])//1000-D):float(x['singleOpenInterest']) for x in get('https://api.bybit.com/v5/market/open-interest',category='linear',symbol=c+'USDT',intervalTime='1d',startTime=sec(a)*1000,endTime=(sec(b)+D)*1000,limit=200)['result']['list']}
def okx_oi(c,a,b):return {day(int(x[0])//1000):float(x[3]) for x in get('https://www.okx.com/api/v5/rubik/stat/contracts/open-interest-history',instId=c+'-USDT-SWAP',period='1Dutc',begin=sec(a)*1000-1,end=sec(b)*1000+1,limit=100)['data']}
def gate(c,d):return [(x['time'],'gate',c,float(x['long_liq_usd_new']),float(x['short_liq_usd_new']),float(x['open_interest_usd'])) for x in get('https://api.gateio.ws/api/v4/futures/usdt/contract_stats',contract=c+'_USDT',interval='1h',limit=24,**{'from':sec(d)}) if sec(d)<=x['time']<sec(d)+D]
def main(start=None):
    c=db.connect();M=[];L=[];bad=[]
    n=max(10,(T0-sec(start))//D) if start else 10
    with ThreadPoolExecutor(6) as p:
        F=[(f'volume {k} {x}',p.submit(volume,k,x,n)) for k in COINS for x in EX]
        for name,f in F:
            try:M+=f.result()
            except Exception as e:bad.append(f'{name}: {e}')
        if start:
            days=[day(t) for t in range(sec(start),T0,D)]
            for u in('BTC','ETH'):
                h=lambda m,s:{r[0] for r in c.execute('SELECT date FROM metrics WHERE metric=? AND asset=? AND source=?',(m,u,s))}
                w=[d for d in days if d not in h('open_interest_usd','binance')];g=[d for d in days if d not in h('perp_basis_pct','binance')]
                q={r[0] for r in c.execute("SELECT date(ts,'unixepoch') FROM liquidations WHERE exchange='gate' AND symbol=? GROUP BY 1 HAVING count(*)=24",(u,))};l=[d for d in days if d not in q]
                J=[('oi',d,p.submit(oi_archive,u,d)) for d in w]+[('basis',d,p.submit(basis,u,d)) for d in g]+[('liq',d,p.submit(gate,u,d)) for d in l];y,k=(bybit_oi(u,w[0],w[-1]),okx_oi(u,w[0],w[-1])) if w else ({},{})
                for a,d,f in J:
                    try:v=f.result()
                    except Exception as e:bad.append(f'{a} {u} {d}: {e}');continue
                    if a=='oi':
                        M.append((d,'open_interest_usd',u,'binance',v[1]))
                        if d in y:M+=[(d,'open_interest_base',u,'bybit',y[d]),(d,'open_interest_usd',u,'bybit',y[d]*v[1]/v[0])]
                        if d in k:M.append((d,'open_interest_usd',u,'okx',k[d]))
                    elif a=='basis':M.append((d,'perp_basis_pct',u,'binance',v))
                    else:L+=v
    with c:
        k=db.put_metrics(c,M);db.put(c,'liquidations',L);c.execute('INSERT INTO runs VALUES(?,?,?,?)',(db.now(),'fill.py',start,f'{k} metric rows, {len(L)} liquidation rows, {len(bad)} failed'))
    print('metrics',k,'liquidation rows',len(L),'failed',len(bad))
    for b in bad:print('FAILED',b)
    sys.exit(1 if bad else 0)
if __name__=='__main__':main(*sys.argv[1:2])
