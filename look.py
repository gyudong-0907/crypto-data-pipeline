"""Read-only tools for the checking agent. Nothing here can change the DB or a file, except the call log logs/agent.log.
usage: python look.py sql "SELECT ..."                      read market.db (at most 200 rows)
       python look.py refetch METRIC ASSET SOURCE DATE      ask the exchange for one stored value again
       python look.py mcp                                   serve both as MCP tools (started by check.py --agent)"""
import json,os,re,sqlite3,sys,time
from datetime import datetime
os.chdir(os.path.dirname(os.path.abspath(__file__)))
TABLES='''metrics(date,metric,asset,source,value): metric은 open_interest_usd, open_interest_base(bybit만), perp_basis_pct, exchange_volume_base, dvol, fx_close 등
ohlcv(ts,exchange,market,symbol,interval,open,high,low,close,volume,quote_volume): 일봉은 interval='1d', ts는 UTC 초
funding(ts,exchange,symbol,rate), liquidations(ts,exchange,symbol,long_usd,short_usd,open_interest_usd)
option_daily, perp_daily(date,exchange,symbol,category,close,volume_usd), check_log(지난 점검 일지), runs(실행 기록), revisions(값이 바뀐 기록)'''
def log(name,args,out):
    os.makedirs('logs',exist_ok=True)
    with open('logs/agent.log','a',encoding='utf-8') as f:f.write(json.dumps(dict(at=f'{datetime.now():%Y-%m-%d %H:%M:%S}',tool=name,args=args,result=out[:300]),ensure_ascii=False)+'\n')
def sql(query):
    c=sqlite3.connect('file:market.db?mode=ro',uri=True);ok={sqlite3.SQLITE_SELECT,sqlite3.SQLITE_READ,sqlite3.SQLITE_FUNCTION,sqlite3.SQLITE_RECURSIVE}
    c.set_authorizer(lambda a,x,y,*_:sqlite3.SQLITE_IGNORE if a==sqlite3.SQLITE_READ and (x,y)==('check_log','evidence') else sqlite3.SQLITE_OK if a in ok else sqlite3.SQLITE_DENY)   # the evidence column reads as empty: the agent must find its own;end=time.time()+10;c.set_progress_handler(lambda:time.time()>end,10000)
    try:
        q=c.execute(query);r=q.fetchmany(201);h=[x[0] for x in q.description or []]
    finally:c.close()
    t='\n'.join([' | '.join(h)]+[' | '.join('' if v is None else f'{v:.8g}' if isinstance(v,float) else str(v) for v in x) for x in r[:200]])+('\n(200행까지만 표시)' if len(r)>200 else '');return t[:20000]
def refetch(metric,asset,source,date):
    import check
    if metric not in check.NAME or metric=='rows' or not re.fullmatch('[A-Z]{2,6}',asset) or not re.fullmatch('[a-z]{2,10}',source) or not re.fullmatch(r'\d{4}-\d\d-\d\d',date):raise ValueError('metric, asset(BTC), source(okx), date(YYYY-MM-DD)를 확인')
    return json.dumps(dict(다시받은값=check.again(metric,asset,source,date)),ensure_ascii=False)
def call(name,args):
    try:out,bad={'sql':sql,'refetch':refetch}[name](**args),False
    except Exception as e:out,bad=f'오류: {type(e).__name__} {str(e)[:200]}',True
    log(name,args,out);return out,bad
P=lambda **k:dict(type='object',properties={n:dict(type='string',description=d) for n,d in k.items()},required=list(k),additionalProperties=False)
TOOLS=[dict(name='sql',description='market.db를 읽는 SELECT 한 문장. 쓰기는 거부됨. 표:\n'+TABLES,inputSchema=P(query='SQLite SELECT 문')),
dict(name='refetch',description='거래소에서 저장된 값 하나를 다시 받는다. 저장된 값과 비교할 때 사용.',inputSchema=P(metric='open_interest_usd, perp_basis_pct, exchange_volume_base, dvol, liq_long, liq_short, close, funding 중 하나',asset='BTC, ETH, SOL, XRP',source='binance, bybit, okx, coinbase, kraken, kucoin, gate, htx, upbit, deribit',date='YYYY-MM-DD (UTC)'))]
def serve():
    """minimal MCP server over stdio: one JSON-RPC message per line"""
    sys.stdin.reconfigure(encoding='utf-8');sys.stdout.reconfigure(encoding='utf-8',newline='\n')
    for line in sys.stdin:
        if not line.strip():continue
        q=json.loads(line);m,p=q.get('method'),q.get('params') or {}
        if 'id' not in q:continue
        r=dict(jsonrpc='2.0',id=q['id'])
        if m=='initialize':r['result']=dict(protocolVersion=p.get('protocolVersion','2025-06-18'),capabilities=dict(tools={}),serverInfo=dict(name='market',version='1'))
        elif m=='ping':r['result']={}
        elif m=='tools/list':r['result']=dict(tools=TOOLS)
        elif m=='tools/call' and p.get('name') in('sql','refetch'):t,bad=call(p['name'],p.get('arguments') or {});r['result']=dict(content=[dict(type='text',text=t)],isError=bad)
        else:r['error']=dict(code=-32601,message='unknown method or tool')
        print(json.dumps(r,ensure_ascii=False),flush=True)
if __name__=='__main__':
    a=sys.argv[1:]
    if a==['mcp']:serve()
    elif a[:1]==['sql'] and len(a)==2:print(call('sql',dict(query=a[1]))[0])
    elif a[:1]==['refetch'] and len(a)==5:print(call('refetch',dict(zip(('metric','asset','source','date'),a[1:])))[0])
    else:print(__doc__+'\n\n'+TABLES)
