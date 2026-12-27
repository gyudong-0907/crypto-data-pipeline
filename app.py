"""Data collection dashboard. run: python -m streamlit run app.py   ->  http://localhost:8501   (reads market.db, never writes to it)"""
import json,os,sqlite3,subprocess,sys
from datetime import datetime,timezone
from html import escape as X
import pandas as pd,plotly.graph_objects as go,streamlit as st,status
BLUE,RED,GREEN,INK,SUB,LINE='#3182f6','#e42939','#00866f','#191f28','#5f6b7a','#e5e8eb'
st.set_page_config(page_title='코인 데이터 수집',page_icon=':material/database:',layout='centered')
st.html('''<style>
.block-container{max-width:920px;padding-top:2.2rem;padding-bottom:4rem}
[data-testid="stTabs"] [role="tab"] p{font-size:17px;font-weight:700}
.card{background:#fff;border-radius:20px;padding:24px 26px;margin-bottom:14px;color:#191f28}
.hero{font-size:28px;font-weight:700;line-height:1.38;margin:0}.hero b{color:#1b64da}
.sub{color:#5f6b7a;font-size:14px;margin:6px 0 0}.ttl{font-size:20px;font-weight:700;margin:0 0 4px}
.st3{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-bottom:14px}.st3 .card{margin:0;padding:18px 20px}.st3 span{color:#5f6b7a;font-size:14px}.st3 strong{display:block;font-size:24px;line-height:1.4}
.row{display:grid;grid-template-columns:44px minmax(0,1fr) 210px 92px;gap:14px;align-items:center;padding:13px 0}.row.l{grid-template-columns:44px minmax(0,1fr) repeat(4,84px)}.row.a{grid-template-columns:minmax(0,1fr) auto}
.ic{width:42px;height:42px;border-radius:50%;background:#e8f3ff;color:#1b64da;display:grid;place-items:center;font-weight:700;font-size:15px}
.nm{font-weight:700;font-size:16px;line-height:1.35}.sm{color:#5f6b7a;font-size:13px;line-height:1.4}.rt{text-align:right;font-variant-numeric:tabular-nums}
.ht{display:flex;gap:1px}.ht i{flex:1;height:18px;border-radius:2px}.y{background:#3182f6}.n{background:#fbc5ca}.z{background:#e5e8eb}
.pill{display:inline-block;border-radius:8px;padding:2px 9px;font-size:13px;font-weight:700}.ok{background:#e8f3ff;color:#1b64da}.no{background:#ffeeee;color:#c9202f}.gy{background:#f2f4f6;color:#4e5968}
[data-testid="stPlotlyChart"]{background:#fff;border-radius:20px;overflow:hidden;margin-bottom:14px}
.lg{font-size:13px;color:#5f6b7a;margin:10px 0 0}.lg i{display:inline-block;width:10px;height:10px;border-radius:3px;margin:0 5px 0 12px}
@media(max-width:640px){.row{grid-template-columns:44px minmax(0,1fr) 84px}.row .ht{grid-column:1/-1;order:9}.row.l{grid-template-columns:44px minmax(0,1fr) 64px 64px}.row.l .hm{display:none}.st3{gap:8px}.st3 .card{padding:14px}.st3 strong{font-size:18px}.hero{font-size:23px}.card{padding:20px 18px}}
</style>''')
DEMO=not os.path.exists('market.db');DB='demo.db' if DEMO else 'market.db'   # demo.db: invented values made by demo.py
@st.cache_data(show_spinner=False)
def load(stamp,today):return status.load(DB)
@st.cache_data(show_spinner=False)
def sql(s,args,stamp):
    c=sqlite3.connect(f'file:{DB}?mode=ro',uri=True)
    try:return pd.read_sql(s,c,params=args)
    finally:c.close()
stamp=lambda:os.path.getmtime(DB)
utc=lambda:datetime.now(timezone.utc)
hhmm=lambda s:f'{s[5:7]}/{s[8:10]} {s[11:16]}' if s else '-'
md=lambda s:f'{int(s[5:7])}월 {int(s[8:10])}일'
card=lambda h:st.html(f'<div class="card">{h}</div>')
ICON={'가격 (일봉)':'가격','펀딩비':'펀딩','옵션 상품별 거래':'옵션','무기한 선물 상품별 거래':'선물','DVOL':'변동','미결제약정':'OI','베이시스':'차이','청산 (24시간)':'청산','거래소별 현물 거래량':'거래','행사가별 옵션 미결제약정':'행사','변동성 곡면':'곡면'}
@st.fragment(run_every='60s')
def collected():
    Z=load(stamp(),str(utc().date()));n=len(Z['rows'])
    card(f'<p class="hero">{md(Z["day"])}<br><b>{Z["ok"]}/{n}</b> 수집 완료</p><p class="sub">{utc():%m/%d %H:%M} UTC 기준, 날짜는 09:00 KST에 바뀜</p>')
    st.html(f'<div class="st3"><div class="card"><span>11/01 이후 수집률</span><strong>{Z["fill"]:.1f}%</strong></div><div class="card"><span>전체 행</span><strong>{Z["total"]:,}</strong></div><div class="card"><span>{DB}</span><strong>{os.path.getsize(DB)/1e6:.1f}MB</strong></div></div>')
    bad=[r for r in Z['rows'] if not r['ok']];gap=[r for r in Z['rows'] if r['ok'] and r['miss']]
    if bad or gap:
        card('<p class="ttl">누락</p>'+''.join(f'<div class="row a"><div><div class="nm">{X(r["n"])}</div><div class="sm">{md(Z["day"])} 데이터 없음</div></div><span class="pill no">미수집</span></div>' for r in bad)+''.join(f'<div class="row a"><div><div class="nm">{X(r["n"])}</div><div class="sm">11/01 이후 {r["miss"]}일 없음{"" if r["back"] else ", 거래소가 과거 값을 제공하지 않음"}</div></div><span class="pill gy">{"재수집 가능" if r["back"] else "복구 불가"}</span></div>' for r in gap))
    ms=sorted({x[:7] for x in Z['days']});yr=len({m[:4] for m in ms})>1
    m=st.segmented_control('월 선택',['전체']+ms,default='전체',key='month',label_visibility='collapsed',format_func=lambda v:v if v=='전체' else (v[2:4]+'년 ' if yr else '')+f'{int(v[5:])}월') or '전체'
    ix=[k for k,x in enumerate(Z['days']) if m=='전체' or x[:7]==m];D=[Z['days'][k] for k in ix]
    def item(r):
        g=[r['g'][k] for k in ix];no=g.count(False);t=sum(r['h'].get(x,0) for x in D)
        heat=''.join(f'<i class="{"y" if v else "n" if r["back"] else "z"}" title="{x} {f"{r['h'][x]:,}행" if v else "없음"}"></i>' for x,v in zip(D,g))
        return f'<div class="row"><div class="ic">{ICON.get(r["n"],r["n"][:2])}</div><div><div class="nm">{X(r["n"])}</div><div class="sm">{X(r["src"])}<br>{hhmm(r["last"])} 저장</div></div><div class="ht">{heat}</div><div class="rt"><span class="pill {"ok" if not no else "no" if r["back"] else "gy"}">{len(D)-no}/{len(D)}일</span><div class="sm">{t:,}행</div></div></div>'
    card(f'<p class="ttl">일간 수집</p><p class="sub" style="margin:0 0 8px">{md(D[0])} ~ {md(D[-1])}, 1칸 = 1일</p>'+''.join(item(r) for r in Z['rows'])+'<p class="lg"><i class="y" style="margin-left:0"></i>수집<i class="n"></i>누락(재수집 가능)<i class="z"></i>누락(복구 불가)</p>')
CN={'open_interest_usd':'미결제약정','perp_basis_pct':'베이시스','exchange_volume_base':'현물 거래량','dvol':'DVOL','liq_long':'롱 청산','liq_short':'숏 청산','close':'종가','funding':'펀딩비','rows':'수집 행 수'}
EN={'okx':'OKX','htx':'HTX','gate':'Gate.io','kucoin':'KuCoin'}
@st.fragment(run_every='60s')
def checks():
    if not sql("select count(*) n from sqlite_master where name in('check_log','check_days')",(),stamp()).n[0]==2 or not len(D:=sql('select * from check_days order by date desc',(),stamp())):card('<p class="ttl">점검 기록 없음</p><p class="sub">daily.py 실행 후 표시</p>');return
    L=sql('select * from check_log order by date desc,id',(),stamp());t=D.iloc[0];w=int(L.verdict.isna().sum());bad=int((L.verdict=='수집 오류 의심').sum())
    card(f'<p class="hero">{md(t.date)} 점검<br>이상 <b>{t.found}건</b></p><p class="sub">값 {t.checked}개를 이전 30일 변동폭과 비교, {hhmm(t.run_at)} UTC 실행</p>')
    st.html(f'<div class="st3"><div class="card"><span>11/01 이후 이상</span><strong>{len(L)}건</strong></div><div class="card"><span>수집 오류 의심</span><strong>{bad}건</strong></div><div class="card"><span>판단 대기</span><strong>{w}건</strong></div></div>')
    if not len(L):return
    ms=sorted(L.date.str[:7].unique());m=st.segmented_control('점검 월',['전체']+ms,default='전체',key='cmonth',label_visibility='collapsed',format_func=lambda v:v if v=='전체' else f'{int(v[5:])}월') or '전체';V=L if m=='전체' else L[L.date.str[:7]==m]
    def item(r):
        v=r.verdict if isinstance(r.verdict,str) else '판단 대기';n=r.metric if r.kind=='누락' else f'{r.asset} {CN.get(r.metric,r.metric)}'
        return f'<div class="row a"><div><div class="nm">{X(n)}</div><div class="sm">{X(EN.get(r.source,r.source.capitalize()))}, {X(r.kind)}{"" if pd.isna(r.score) else f" (평소 변동의 {abs(r.score):.1f}배)"}</div>'+(f'<div class="sm" style="color:#191f28;margin-top:3px">{X(r.reason)}</div><div class="sm">{X(r.judged_by)}</div>' if isinstance(r.reason,str) else '')+f'</div><span class="pill {"no" if v=="수집 오류 의심" else "ok" if v in("실제 움직임","해결") else "gy"}">{X(v)}</span></div>'
    for d,g in V.groupby('date',sort=False):card(f'<p class="ttl">{md(d)} <span class="sm">{len(g)}건</span></p>'+''.join(item(r) for r in g.itertuples()))
def live():
    st.session_state.setdefault('msg',None)
    L=json.load(open('live_sample.json',encoding='utf-8')) if os.path.exists('live_sample.json') else None
    if L:
        R=L['rows'];ok=[r for r in R if 'err' not in r and r['trade']+r['book']];gb=sum(r['bytes']/r.get('sec',30) for r in ok)*86400/1e9
        card(f'<p class="hero">거래소 연결 시험<br><b>{len(ok)}/{len(R)}</b> 연결</p><p class="sub">{L["at"]} UTC, 30초 측정, DB에는 저장하지 않음</p>')
        c=lambda a,b,h='':f'<div class="rt {h}"><div class="sm">{a}</div><div class="nm">{b}</div></div>'
        card('<p class="ttl">실시간 연결</p>'+''.join(f'<div class="row l"><div class="ic">{r["ex"][:2]}</div><div><div class="nm">{r["ex"]}</div><div class="sm">{r["what"]}</div></div>'+(c('체결/초',f'{r["trade"]/r["sec"]:.1f}')+c('호가/초',f'{r["book"]/r["sec"]:.1f}')+c('최대 공백',f'{r["gap"]:.1f}초','hm')+c('하루 예상',f'{r["bytes"]/r["sec"]*86400/1e9:.1f}GB','hm') if r in ok else '<div class="rt" style="grid-column:3/-1"><span class="pill no">연결 실패</span></div>')+'</div>' for r in R)+f'<p class="lg">전부 저장 시 하루 약 {gb:.1f}GB(압축 전)</p>')
    else:card('<p class="ttl">측정 기록 없음</p><p class="sub">거래소 5곳의 체결과 호가 수신량을 30초 동안 측정</p>')
    if not DEMO and st.button('연결 시험 (30초)',type='primary',width='stretch'):
        with st.spinner('거래소 5곳 측정 중 (30초)'):
            try:p=subprocess.run([sys.executable,'live_test.py','live_sample.json'],capture_output=True,timeout=90);st.session_state.msg=None if p.returncode==0 else '측정 실패. 인터넷 연결을 확인하세요.'
            except subprocess.TimeoutExpired:st.session_state.msg='90초 초과로 중단됨. 잠시 후 다시 실행하세요.'
        st.rerun()
    if st.session_state.msg:st.error(st.session_state.msg)
def market():
    d=sql("select date(ts,'unixepoch') d,symbol,close from ohlcv where exchange='binance' and market='spot' and interval='1d' order by ts",(),stamp()).pivot(index='d',columns='symbol',values='close');names={'BTC':'비트코인','ETH':'이더리움','SOL':'솔라나','XRP':'리플'}
    a,b=st.columns([1,1]);u=a.segmented_control('코인',list(names),default='BTC',format_func=names.get,label_visibility='collapsed') or 'BTC';per=b.segmented_control('기간',['1개월','3개월','1년','전체'],default='3개월',label_visibility='collapsed') or '3개월'
    s=d[u].dropna();ch=(s.iloc[-1]/s.iloc[-2]-1)*100;k={'1개월':31,'3개월':92,'1년':366}.get(per,len(s));w=s.iloc[-k:];up=w.iloc[-1]>=w.iloc[0];fmt=lambda v:f'${v:,.2f}' if v>=10 else f'${v:,.4f}'
    card(f'<div class="sm">{names[u]} {md(s.index[-1])} 종가</div><p class="hero">{fmt(s.iloc[-1])}</p><p style="margin:2px 0 0;font-weight:700;color:{RED if ch>=0 else "#1b64da"}">전일 대비 {ch:+.2f}%</p>')
    f=go.Figure(go.Scatter(x=w.index,y=w.values,mode='lines',line=dict(color=RED if up else BLUE,width=2.2),hovertemplate='%{x|%Y-%m-%d}<br><b>$%{y:,.4~f}</b><extra></extra>'))
    f.update_layout(height=320,margin=dict(l=20,r=74,t=22,b=36),paper_bgcolor='#fff',plot_bgcolor='#fff',font=dict(family='Pretendard',color=SUB,size=13),hovermode='x',xaxis=dict(showgrid=False,tickformat='%Y/%m' if len(w)>400 else '%m/%d',nticks=6),yaxis=dict(side='right',gridcolor=LINE,tickprefix='$',tickformat=',.0f' if w.max()>=1000 else ',.2f',nticks=5,automargin=False),dragmode=False)
    st.plotly_chart(f,width='stretch',config={'displayModeBar':False},theme=None,key=f'px_{u}_{per}')
    q=d.ffill().iloc[-2:]
    card('<p class="ttl">다른 코인</p>'+''.join(f'<div class="row" style="grid-template-columns:44px minmax(0,1fr) auto"><div class="ic">{c}</div><div><div class="nm">{names[c]}</div><div class="sm">{c}</div></div><div class="rt"><div class="nm">{fmt(q[c].iloc[1])}</div><div class="sm" style="font-weight:700;color:{RED if q[c].iloc[1]>=q[c].iloc[0] else "#1b64da"}">{(q[c].iloc[1]/q[c].iloc[0]-1)*100:+.2f}%</div></div></div>' for c in names if c!=u)+'<p class="lg">Binance 현물 일봉 종가(UTC). 빨강 상승, 파랑 하락</p>')
TS="strftime('%Y-%m-%d %H:%M',ts,'unixepoch') 시각"
TB={'옵션 거래 순위':('select * from top_options where rank<=30','date','instrument','date desc,rank'),'무기한 선물 거래 순위':('select * from top_perps where rank<=30','date','symbol','date desc,exchange,rank'),'가격 (일봉)':("select date(ts,'unixepoch') date,exchange,market,symbol,open,high,low,close,volume,quote_volume from ohlcv where interval='1d'",'date','symbol','date desc,exchange,market,symbol'),
'펀딩비':("select date(ts,'unixepoch') date,strftime('%H:%M',ts,'unixepoch') time_utc,exchange,symbol,rate from funding",'date','symbol','date desc,time_utc desc,exchange,symbol'),'청산':("select date(ts,'unixepoch') date,strftime('%H:%M',ts,'unixepoch') time_utc,exchange,symbol,long_usd,short_usd,open_interest_usd from liquidations",'date','symbol','date desc,time_utc desc,symbol'),'일별 지표':('select date,metric,asset,source,value from metrics','date',"metric||' '||asset",'date desc,metric,asset')}
def data():
    a,b=st.columns(2);t=a.selectbox('데이터',list(TB));w=b.text_input('검색',placeholder='예: BTC');s,dc,kc,o=TB[t];z=sql(f'select min({dc}) a,max({dc}) b from ({s})',(),stamp()).iloc[0];lo,hi=(datetime.strptime(v,'%Y-%m-%d').date() for v in z)
    r=st.date_input('기간 (UTC)',(max(lo,hi-pd.Timedelta(days=6)),hi),min_value=lo,max_value=hi,key='r_'+t)
    if len(r)<2:st.info('종료일을 선택하세요.');return
    q=f'from ({s}) where {dc} between ? and ? and {kc} like ?';ar=(str(r[0]),str(r[1]),f'%{w.strip()}%');n=int(sql('select count(*) n '+q,ar,stamp()).n[0]);D=sql(f'select * {q} order by {o} limit 5000',ar,stamp())
    st.markdown(f'**{n:,}행**'+(' 중 최근 5,000행 표시' if n>5000 else ''))
    if n:st.dataframe(D,hide_index=True,width='stretch',height=460);st.download_button(f'CSV 다운로드 ({len(D):,}행)',D.to_csv(index=False).encode('utf-8-sig'),f'{"샘플_" if DEMO else ""}{t}_{r[0]}_{r[1]}.csv','text/csv',width='stretch')
    else:st.info('검색 결과 없음. 검색어나 기간을 확인하세요.')
if DEMO:card('<p class="ttl">샘플 데이터</p><p class="sub">화면 확인용으로 만든 가상의 값. 실제 시세와 거래량이 아님. 실시간 탭의 연결 시험 결과만 실제 측정</p>')
for t,f in zip(st.tabs(['수집 현황','점검','실시간','시장','데이터']),(collected,checks,live,market,data)):
    with t:f()
