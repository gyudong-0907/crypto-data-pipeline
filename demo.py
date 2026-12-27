"""Make demo.db: the same tables as market.db filled with INVENTED numbers, so the dashboard can be shown without redistributing exchange data.
usage: python demo.py"""
import json,math,os
from datetime import date,timedelta
import numpy as np
import db,check
UNTIL,START=date(2026,12,26),date(2026,11,1);D=86400
sec=lambda d:int((d-date(1970,1,1)).days*D);R=np.random.default_rng(7);COINS={'BTC':100000,'ETH':4000,'SOL':200,'XRP':2};EX=['binance','bybit','okx','coinbase','kraken','kucoin','gate','htx','upbit']
if os.path.exists('demo.db'):os.remove('demo.db')
c=db.connect('demo.db');c.executescript(check.SCHEMA+'''CREATE TABLE demo_info(until TEXT);
CREATE TABLE option_daily(date TEXT,exchange TEXT,instrument TEXT,underlying TEXT,settle TEXT,expiry TEXT,strike REAL,type TEXT,trades INTEGER,amount REAL,notional_usd REAL,premium_usd REAL,buy_notional_usd REAL,block_notional_usd REAL,avg_iv REAL,PRIMARY KEY(exchange,instrument,date)) WITHOUT ROWID;
CREATE TABLE perp_daily(date TEXT,exchange TEXT,symbol TEXT,category TEXT,close REAL,volume_usd REAL,PRIMARY KEY(exchange,symbol,date)) WITHOUT ROWID;
CREATE TABLE product_days(date TEXT,source TEXT,rows INTEGER,saved_at TEXT,PRIMARY KEY(source,date)) WITHOUT ROWID;
CREATE TABLE option_oi(ts INTEGER,exchange TEXT,instrument TEXT,underlying TEXT,settle TEXT,expiry TEXT,strike REAL,type TEXT,open_interest REAL,index_price REAL,PRIMARY KEY(exchange,ts,instrument)) WITHOUT ROWID;
CREATE TABLE vol_surface(ts INTEGER,currency TEXT,expiry TEXT,days REAL,point TEXT,call_delta REAL,strike REAL,iv REAL,PRIMARY KEY(currency,ts,expiry,point)) WITHOUT ROWID;
CREATE VIEW top_options AS SELECT date,rank() OVER(PARTITION BY date ORDER BY notional_usd DESC) rank,instrument,underlying,settle,CAST(julianday(expiry)-julianday(date) AS INTEGER) days_to_expiry,strike,type,trades,round(notional_usd/1e6,1) notional_musd,round(premium_usd/1e6,2) premium_musd,round(100*block_notional_usd/notional_usd) block_pct,round(avg_iv,1) avg_iv FROM option_daily;
CREATE VIEW top_perps AS SELECT date,exchange,rank() OVER(PARTITION BY date,exchange ORDER BY volume_usd DESC) rank,symbol,category,round(volume_usd/1e6,1) volume_musd,close FROM perp_daily;''')
c.execute('INSERT INTO demo_info VALUES(?)',(str(UNTIL),));saved=str(UNTIL+timedelta(1))+'T00:10:00Z'
days=[date(2025,1,1)+timedelta(i) for i in range((UNTIL-date(2025,1,1)).days+1)];new=[d for d in days if d>=START]
common=R.normal(0,.018,len(days));P={}
for a,p in COINS.items():P[a]=p*np.exp(np.cumsum(common+R.normal(0,.012,len(days))))
for a in COINS:
    for ex,mk,k in(('binance','spot',1),('binance','perp',1.0002),('upbit','spot',1400)):
        x=P[a]*k;o=np.r_[x[0],x[:-1]];w=np.abs(R.normal(0,.008,(2,len(days))));v=R.lognormal(16,.4,len(days))/COINS[a]*50
        db.put(c,'ohlcv',[(sec(d),ex,mk,a,'1d',float(o[i]),float(max(o[i],x[i])*(1+w[0,i])),float(min(o[i],x[i])*(1-w[1,i])),float(x[i]),float(v[i]),float(v[i]*x[i])) for i,d in enumerate(days)])
    base=0.0
    for d in new:
        for h in range(3):
            base=.8*base+R.normal(0,3e-5)
            db.put(c,'funding',[(sec(d)+h*28800,e,a,float(base+5e-5+R.normal(0,1e-5))) for e in('binance','bybit','okx')])
put=[]
for a,k in(('BTC',60000),('ETH',600000)):
    oi=dict(zip(('binance','bybit','okx'),(k*1.6,k*.7,k*.5)));dv=50.0
    for d in new:
        i=days.index(d);g=R.normal(0,.015);dv=max(25,dv+.15*(50-dv)+R.normal(0,1.8)-120*min(0,common[i]+.02))
        put+=[(str(d),'dvol',a,'deribit',dv),(str(d),'perp_basis_pct',a,'binance',float(R.normal(-.03,.02)))]
        for e in oi:oi[e]*=math.exp(g+R.normal(0,.006));put.append((str(d),'open_interest_usd',a,e,float(oi[e]*P[a][i])))
        db.put(c,'liquidations',[(sec(d)+h*3600,'gate',a,float(R.lognormal(11,1.2)),float(R.lognormal(11,1.2)),float(oi['okx']*P[a][i]*.4)) for h in range(24)])
for a in COINS:
    for n,e in enumerate(EX):
        for d in new:put.append((str(d),'exchange_volume_base',a,e,float(R.lognormal(15-n*.35,.3)/COINS[a]*40)))
db.put_metrics(c,put)
perps=['BTC','ETH','SOL','XRP','DOGE','ADA','LINK','AVAX','SUI','LTC','DOT','UNI','NEAR','APT','ARB','OP','ATOM','FIL','TRX','BCH'];last={}
for d in new:
    i=days.index(d);O=[]
    for a in('BTC','ETH'):
        for n in(1,7,28,90):
            x=d+timedelta(n)
            for m in(.85,.92,.97,1,1.03,1.08,1.15):
                st=round(P[a][i]*m/(1000 if a=='BTC' else 50))*(1000 if a=='BTC' else 50)
                for t in'CP':
                    amt=float(R.lognormal(4,1)*(1 if a=='BTC' else 12));no=amt*P[a][i];iv=float(48+60*(m-1)**2*10+R.normal(0,2))
                    O.append((str(d),'deribit',f'{a}-{x.day}{x:%b}{x:%y}-{st}-{t}'.upper(),a,'coin',str(x),float(st),t,int(R.integers(5,400)),amt,no,no*iv/100*math.sqrt(n/365)*.4,no*float(R.uniform(.3,.7)),no*float(R.choice([0,0,.3,.6])),iv))
    db.put(c,'option_daily',O);Q=[(str(d),e,s+'USDT','crypto',float(P[s][i]) if s in P else float(R.uniform(.5,30)),float(R.lognormal(22-k*.28-(e=='bybit')*.6,.25))) for e in('binance','bybit') for k,s in enumerate(perps)]
    db.put(c,'perp_daily',Q);db.put(c,'product_days',[(str(d),'deribit_options',len(O),saved),(str(d),'perps',len(Q),saved)])
    if d>=date(2026,12,20):   # live-only values: collected from the 20th on
        ts=sec(d)+D+600;db.put(c,'option_oi',[(ts,'deribit',o[2],o[3],o[4],o[5],o[6],o[7],o[9]*6,float(P[o[3]][i])) for o in O])
        db.put(c,'vol_surface',[(ts,a,str(d+timedelta(n)),float(n),p,x,float(P[a][i]*(1.25-x*.5)),float(46+n*.02+40*(x-.5)**2-6*(x-.5)*-1)) for a in('BTC','ETH') for n in(7,28,90) for p,x in(('10P',.9),('25P',.75),('ATM',.5),('25C',.25),('10C',.1))])
c.execute('UPDATE metrics SET first_seen_at=?,updated_at=?',(saved,saved));c.executemany('INSERT INTO runs VALUES(?,?,?,?)',[(saved,s,str(UNTIL),'sample') for s in('backfill.py','deriv.py','options.py')])
# a few invented findings, so the journal can be shown
J=[('2026-11-14','급변','dvol','BTC','deribit',7.1,'실제 움직임','재확인 값이 같고 같은 날 BTC 가격이 크게 내렸음. ETH DVOL도 함께 올라 실제 움직임으로 봄.'),
('2026-12-03','급변','open_interest_usd','ETH','bybit',6.4,'실제 움직임','재확인 값이 같고 Binance와 OKX 미결제약정도 같은 방향으로 늘어 실제 움직임으로 봄.'),
('2026-12-15','급변','exchange_volume_base','SOL','gate',-11.8,'수집 오류 의심','재확인 값이 저장된 값의 약 40배이고 다른 거래소 거래량은 평소와 비슷함. 재확인 값으로 바꾸자고 제안함.'),
('2026-12-22','급변','perp_basis_pct','ETH','binance',26.3,'수집 오류 의심','재확인 값과 0.3%p 넘게 다르고 앞뒤 날은 평소 수준임. 재확인 값으로 바꾸자고 제안함.'),
('2026-12-23','급변','perp_basis_pct','ETH','binance',-24.9,'판단 보류','이날 값은 재확인 값과 같음. 전날 값이 잘못돼 급변으로 잡힌 것으로 보여, 전날 값을 고친 뒤 다시 점검해야 함.')]
for d,k,m,a,s,z,v,r in J:c.execute('INSERT INTO check_log(date,kind,metric,asset,source,value,score,evidence,verdict,reason,judged_by,judged_at,found_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(d,k,m,a,s,None,z,json.dumps({}),v,r,'AI 에이전트 (예시)',saved,saved))
for i,d in enumerate(new):c.execute('INSERT INTO check_days VALUES(?,?,?,?,?)',(str(d),min(73,34+3*i),sum(j[0]==str(d) for j in J),0,saved))
c.commit();c.execute('VACUUM');c.close();print(f"demo.db {os.path.getsize('demo.db')/1e6:.1f}MB")
