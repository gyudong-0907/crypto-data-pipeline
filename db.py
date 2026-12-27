"""Shared SQLite helpers for market.db"""
import sqlite3
from datetime import datetime,timezone
SCHEMA='''
CREATE TABLE IF NOT EXISTS ohlcv(ts INTEGER,exchange TEXT,market TEXT,symbol TEXT,interval TEXT,open REAL,high REAL,low REAL,close REAL,volume REAL,quote_volume REAL,PRIMARY KEY(exchange,market,symbol,interval,ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS funding(ts INTEGER,exchange TEXT,symbol TEXT,rate REAL,PRIMARY KEY(exchange,symbol,ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS liquidations(ts INTEGER,exchange TEXT,symbol TEXT,long_usd REAL,short_usd REAL,open_interest_usd REAL,PRIMARY KEY(exchange,symbol,ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS orderbook_depth(ts INTEGER,exchange TEXT,symbol TEXT,bp INTEGER,mid REAL,bid_usd REAL,ask_usd REAL,PRIMARY KEY(exchange,symbol,ts,bp)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS coin_snapshot(date TEXT,coin_id TEXT,symbol TEXT,name TEXT,rank INTEGER,price REAL,market_cap REAL,volume_24h REAL,change_24h_pct REAL,collected_at TEXT,PRIMARY KEY(date,coin_id)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS metrics(date TEXT,metric TEXT,asset TEXT,source TEXT,value REAL,first_seen_at TEXT,updated_at TEXT,PRIMARY KEY(metric,asset,source,date)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS revisions(date TEXT,metric TEXT,asset TEXT,source TEXT,old_value REAL,new_value REAL,changed_at TEXT);
CREATE TABLE IF NOT EXISTS catalog(metric TEXT PRIMARY KEY,description TEXT,unit TEXT,lag_days INTEGER,caveat TEXT);
CREATE TABLE IF NOT EXISTS runs(run_at TEXT,script TEXT,brief_date TEXT,note TEXT);
DROP VIEW IF EXISTS kimchi_premium;
CREATE VIEW kimchi_premium AS
 SELECT date(u.ts,'unixepoch') date,u.symbol,u.close upbit_krw,b.close binance_usdt,
 (SELECT value FROM metrics WHERE metric='fx_close' AND asset='USD/KRW' AND source='yahoo' AND date<=date(u.ts,'unixepoch') ORDER BY date DESC LIMIT 1) usdkrw,
 (u.close/(b.close*(SELECT value FROM metrics WHERE metric='fx_close' AND asset='USD/KRW' AND source='yahoo' AND date<=date(u.ts,'unixepoch') ORDER BY date DESC LIMIT 1))-1)*100 premium_pct
 FROM ohlcv u JOIN ohlcv b ON b.ts=u.ts AND b.symbol=u.symbol AND b.exchange='binance' AND b.market='spot' AND b.interval='1d'
 WHERE u.exchange='upbit' AND u.interval='1d';
'''
now=lambda:datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
def fx_close(daily,hourly=None):
    """{date: close at the end of that UTC day}. Yahoo's daily FX 'close' is really the price at the START of the day,
    so day D closes at the open of the next bar; hourly bars (last 2 years) replace that where available."""
    H=lambda t,h=0:datetime.fromtimestamp(t+h*3600,timezone.utc)
    q=daily['indicators']['quote'][0];b=[(H(t,2).strftime('%Y-%m-%d'),o) for t,o in zip(daily['timestamp'],q['open']) if o]
    o={d:n for (d,_),(_,n) in zip(b,b[1:])}
    if hourly:
        g=[(t,c) for t,c in zip(hourly['timestamp'],hourly['indicators']['quote'][0]['close']) if c and H(t).weekday()<5]
        first=H(g[0][0]).strftime('%Y-%m-%d')
        o.update({k:v for k,v in {H(t).strftime('%Y-%m-%d'):c for t,c in g}.items() if k>first})
    return o
def connect(p='market.db'):
    c=sqlite3.connect(p,timeout=60);c.executescript(SCHEMA);return c
def put(c,table,rows):
    rows=list(rows)
    if rows:c.executemany(f"INSERT OR REPLACE INTO {table} VALUES({','.join('?'*len(rows[0]))})",rows)
    return len(rows)
def put_metrics(c,rows):
    """rows: (date,metric,asset,source,value). Keeps first_seen_at and logs changed values."""
    t=now();n=0
    for d,m,a,s,v in rows:
        if v is None or v!=v:continue
        v=float(v);o=c.execute('SELECT value FROM metrics WHERE metric=? AND asset=? AND source=? AND date=?',(m,a,s,d)).fetchone()
        if o is None:c.execute('INSERT INTO metrics VALUES(?,?,?,?,?,?,?)',(d,m,a,s,v,t,t))
        elif abs(o[0]-v)>1e-9*max(1,abs(v)):
            c.execute('INSERT INTO revisions VALUES(?,?,?,?,?,?,?)',(d,m,a,s,o[0],v,t));c.execute('UPDATE metrics SET value=?,updated_at=? WHERE metric=? AND asset=? AND source=? AND date=?',(v,t,m,a,s,d))
        n+=1
    return n
