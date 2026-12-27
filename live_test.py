import asyncio,json,time,sys
import importlib.util as iu
print('websockets',bool(iu.find_spec('websockets')),'aiohttp',bool(iu.find_spec('aiohttp')),'websocket-client',bool(iu.find_spec('websocket')))
import websockets
T=30
F={('Binance','BTCUSDT 현물'):('wss://stream.binance.com:9443/stream?streams=btcusdt@trade/btcusdt@depth20@100ms',None,lambda m:'trade' if '@trade' in m.get('stream','') else 'book' if '@depth' in m.get('stream','') else None),
('Bybit','BTCUSDT 무기한'):('wss://stream.bybit.com/v5/public/linear',{'op':'subscribe','args':['publicTrade.BTCUSDT','orderbook.50.BTCUSDT']},lambda m:'trade' if m.get('topic','').startswith('publicTrade') else 'book' if m.get('topic','').startswith('orderbook') else None),
('Coinbase','BTC-USD 현물'):('wss://ws-feed.exchange.coinbase.com',{'type':'subscribe','product_ids':['BTC-USD'],'channels':['matches','level2_batch']},lambda m:'trade' if m.get('type')=='match' else 'book' if m.get('type')=='l2update' else None),
('Upbit','KRW-BTC 현물'):('wss://api.upbit.com/websocket/v1',[{'ticket':'t'},{'type':'trade','codes':['KRW-BTC']},{'type':'orderbook','codes':['KRW-BTC']}],lambda m:{'trade':'trade','orderbook':'book'}.get(m.get('type'))),
('Deribit','BTC 옵션·선물'):('wss://www.deribit.com/ws/api/v2',{'jsonrpc':'2.0','id':1,'method':'public/subscribe','params':{'channels':['trades.option.BTC.100ms','book.BTC-PERPETUAL.none.20.100ms']}},lambda m:'trade' if m.get('params',{}).get('channel','').startswith('trades') else 'book' if m.get('params',{}).get('channel','').startswith('book') else None)}
async def one(k,u,sub,kind):
    r=dict(ex=k[0],what=k[1],trade=0,book=0,bytes=0,gap=0)
    try:
        async with websockets.connect(u,open_timeout=10,max_size=None) as w:
            if sub:await w.send(json.dumps(sub))
            s=last=time.time()
            while time.time()-s<T:
                try:x=await asyncio.wait_for(w.recv(),max(.01,s+T-time.time()))
                except asyncio.TimeoutError:break
                q=kind(json.loads(x))
                if q:n=time.time();r['gap']=max(r['gap'],n-last);last=n;r[q]+=1;r['bytes']+=len(x)
            r['gap']=round(max(r['gap'],time.time()-last),2);r['sec']=round(time.time()-s,1)
    except Exception as e:r['err']=type(e).__name__+' '+str(e)[:100]
    return r
async def main():return await asyncio.gather(*(one(k,*v) for k,v in F.items()))
t=time.strftime('%Y-%m-%d %H:%M',time.gmtime());R=asyncio.run(main());[print(x) for x in R];json.dump(dict(at=t,rows=R),open(sys.argv[1],'w',encoding='utf-8'),ensure_ascii=False)
