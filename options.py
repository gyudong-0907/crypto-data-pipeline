"""Deribit BTC/ETH option chain snapshot -> market.db (option_chain, vol_surface, DVOL). Public data, no login.
usage: python options.py        take a snapshot now and store it"""
import requests,time,json,db,numpy as np,pandas as pd
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from scipy.stats import norm
from scipy.optimize import brentq
B='https://www.deribit.com/api/v2/public/';YR=365*86400
SCHEMA='''
CREATE TABLE IF NOT EXISTS option_chain(ts INTEGER,currency TEXT,instrument TEXT,expiry TEXT,strike REAL,type TEXT,days REAL,forward REAL,index_price REAL,mark_price REAL,bid REAL,ask REAL,mark_iv REAL,bid_iv REAL,ask_iv REAL,delta REAL,open_interest REAL,volume_24h REAL,PRIMARY KEY(currency,ts,instrument)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS vol_surface(ts INTEGER,currency TEXT,expiry TEXT,days REAL,point TEXT,call_delta REAL,strike REAL,iv REAL,PRIMARY KEY(currency,ts,expiry,point)) WITHOUT ROWID;
'''
def get(u):
    for a in range(4):
        r=requests.get(B+u,timeout=30)
        if r.status_code==429:time.sleep(2*(a+1));continue
        r.raise_for_status();return r.json()['result']
    raise RuntimeError('rate limited')
def black(F,K,T,v,call):
    """undiscounted Black-76 value in units of the coin (Deribit quotes premium / forward)"""
    s=v*np.sqrt(T);d1=(np.log(F/K)+s*s/2)/s;w=np.where(call,1,-1);return w*(F*norm.cdf(w*d1)-K*norm.cdf(w*(d1-s)))/F
def implied(p,F,K,T,call):
    lo=max((F-K if call else K-F)/F,0)
    if not p or p<=lo+1e-9:return np.nan
    try:return brentq(lambda v:float(black(F,K,T,v,call))-p,.01,10)*100
    except ValueError:return np.nan
def chain(c):
    with ThreadPoolExecutor(2) as x:a=x.submit(get,f'get_book_summary_by_currency?currency={c}&kind=option');b=x.submit(get,f'get_instruments?currency={c}&kind=option&expired=false');book,inst=a.result(),b.result()
    I={i['instrument_name']:i for i in inst};r=[]
    for q in book:
        i=I.get(q['instrument_name'])
        if not i or not q.get('mark_iv'):continue
        ts=q['creation_timestamp']//1000;T=(i['expiration_timestamp']/1000-ts)/YR
        if T<=0:continue
        F,K,call=q['underlying_price'],i['strike'],i['option_type']=='call';s=q['mark_iv']/100*np.sqrt(T);nd=norm.cdf((np.log(F/K)+s*s/2)/s)
        r.append(dict(ts=ts,currency=c,instrument=q['instrument_name'],expiry=datetime.fromtimestamp(i['expiration_timestamp']/1000,timezone.utc).strftime('%Y-%m-%d'),strike=K,type='C' if call else 'P',days=T*365,forward=F,index_price=q['estimated_delivery_price'],mark_price=q['mark_price'],bid=q['bid_price'],ask=q['ask_price'],mark_iv=q['mark_iv'],bid_iv=implied(q['bid_price'],F,K,T,call),ask_iv=implied(q['ask_price'],F,K,T,call),delta=nd if call else nd-1,open_interest=q['open_interest'],volume_24h=q['volume']))
    d=pd.DataFrame(r);d['ts']=int(d.ts.median());return d
PTS={'10P':.90,'25P':.75,'ATM':None,'25C':.25,'10C':.10}
def otm(g):
    g=g[(g.type=='C')==(g.strike>=g.forward)].sort_values('strike').copy();g['cd']=np.where(g.type=='C',g.delta,g.delta+1);g['k']=np.log(g.strike/g.forward);return g
def surface(d):
    """IV at standard points of each expiry, linear between listed strikes, never extrapolated"""
    o=[]
    for e,g in d.groupby('expiry'):
        g=otm(g)
        for n,x in PTS.items():
            if n=='ATM':
                if g.k.min()<0<g.k.max():o.append((e,g.days.iloc[0],n,.5,g.forward.iloc[0],float(np.interp(0,g.k,g.mark_iv))))
            elif g.cd.min()<=x<=g.cd.max():
                h=g.sort_values('cd');o.append((e,g.days.iloc[0],n,x,float(np.exp(np.interp(x,h.cd,h.k))*g.forward.iloc[0]),float(np.interp(x,h.cd,h.mark_iv))))
    return pd.DataFrame(o,columns=['expiry','days','point','call_delta','strike','iv'])
def dvol(c):
    """daily DVOL candles; Deribit publishes them from 2021-03-24"""
    end=int(time.time()*1000);o={}
    while True:
        r=get(f'get_volatility_index_data?currency={c}&start_timestamp=1616457600000&end_timestamp={end}&resolution=1D')
        o.update({x[0]:x[4] for x in r['data']})
        if not r.get('continuation') or not r['data']:break
        end=r['continuation']
    now=int(time.time())//86400*86400000
    return {t:v for t,v in o.items() if t<now}
def store(c_,d):
    rows=lambda f:[tuple(None if x!=x else x for x in r) for r in f.itertuples(index=False,name=None)]
    c_.executescript(SCHEMA);n=db.put(c_,'option_chain',rows(d));s=surface(d);s.insert(0,'currency',d.currency.iloc[0]);s.insert(0,'ts',int(d.ts.iloc[0]));db.put(c_,'vol_surface',rows(s));return n,len(s)
if __name__=='__main__':
    c_=db.connect()
    with ThreadPoolExecutor(4) as x:
        A=[x.submit(chain,c) for c in('BTC','ETH')];V=[x.submit(dvol,c) for c in('BTC','ETH')]
        for a,v,c in zip(A,V,('BTC','ETH')):
            d=a.result();print(c,'options,surface points',store(c_,d),datetime.fromtimestamp(int(d.ts.iloc[0]),timezone.utc));h=v.result()
            print('  DVOL days',db.put_metrics(c_,[(datetime.fromtimestamp(t/1000,timezone.utc).strftime('%Y-%m-%d'),'dvol',c,'deribit',y) for t,y in h.items()]))
    db.put(c_,'catalog',[('dvol','Deribit 30일 내재변동성 지수 일 마감','연율 %',0,'2021-03-24부터 제공')]);c_.execute('INSERT INTO runs VALUES(?,?,?,?)',(db.now(),'options.py',None,'option snapshot'));c_.commit()
