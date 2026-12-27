"""Collection status of market.db, shared by app.py and dashboard.py"""
import sqlite3
from datetime import date,timedelta,datetime,timezone
START=date(2026,11,1);T="date(ts,'unixepoch')"
def load(path='market.db'):
    c=sqlite3.connect(f'file:{path}?mode=ro',uri=True);q=lambda s,*a:c.execute(s,a).fetchall()
    D=date.fromisoformat(q('select until from demo_info')[0][0]) if q("select 1 from sqlite_master where name='demo_info'") else datetime.now(timezone.utc).date()-timedelta(1);d=str(D);days=[str(START+timedelta(i)) for i in range((D-START).days+1)]
    M=lambda m:f"select date,count(*) from metrics where metric='{m}' group by 1"
    # a snapshot belongs to the day that ended at most 12 h before it was taken
    SN=lambda t:f"select date(ts-86400,'unixepoch'),count(*) from {t} where ts%86400<43200 group by 1"
    run=lambda s:q('select max(run_at) from runs where script=?',s)[0][0];upd=lambda m:q('select max(updated_at) from metrics where metric=?',m)[0][0];pr=lambda s:q('select max(saved_at) from product_days where source=?',s)[0][0]
    nx=q("select max(n) from (select count(distinct source) n from metrics where metric='exchange_volume_base' group by date)")[0][0]
    # name, source, days query, last save, past values can still be downloaded
    S=[('가격 (일봉)','Binance',f"select {T},count(*) from ohlcv where interval='1d' and exchange='binance' group by 1",run('backfill.py'),1),('펀딩비','Binance, Bybit, OKX',f"select {T},count(*) from funding group by 1 having count(distinct exchange)=3",run('backfill.py'),1),
    ('옵션 상품별 거래','Deribit','select date,count(*) from option_daily group by 1',pr('deribit_options'),1),('무기한 선물 상품별 거래','Binance, Bybit','select date,count(*) from perp_daily group by 1',pr('perps'),1),('DVOL','Deribit',M('dvol'),upd('dvol'),1),
    ('미결제약정','Binance, Bybit, OKX',M('open_interest_usd')+' having count(distinct source)=3',upd('open_interest_usd'),1),('베이시스','Binance',M('perp_basis_pct'),upd('perp_basis_pct'),1),('청산 (24시간)','Gate.io',f"select {T},count(*) from liquidations group by 1 having count(*)=48",run('deriv.py'),1),
    ('거래소별 현물 거래량',f'현물 거래소 {nx}곳 모두',M('exchange_volume_base')+f' having count(distinct source)>={nx}',upd('exchange_volume_base'),1),('행사가별 옵션 미결제약정','Deribit',SN('option_oi'),run('deriv.py'),0),('변동성 곡면','Deribit',SN('vol_surface'),run('options.py'),0)]
    rows=[]
    for n,src,s,last,back in S:
        h=dict(q(s));g=[x in h for x in days];rows.append(dict(h=h,n=n,src=src,ok=g[-1],cnt=h.get(d),g=g,last=last,back=back,miss=g.count(False)))
    total=sum(q(f'select count(*) from {t}')[0][0] for t,in q("select name from sqlite_master where type='table' and name not like 'sqlite_%'"))
    return dict(day=d,days=days,rows=rows,ok=sum(r['ok'] for r in rows),total=total,fill=sum(sum(r['g']) for r in rows)/sum(len(r['g']) for r in rows)*100)
