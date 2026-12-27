"""Write the dashboard as one HTML file for GitHub Pages: collection status, check journal and connection test as of the last stored day.
Exchange prices and volumes are left out on purpose (their terms restrict redistribution).
usage: python page.py [docs/index.html]"""
import json,os,re,sqlite3,sys
from html import escape as X
import status
OUT=sys.argv[1] if len(sys.argv)>1 else 'docs/index.html';DB='market.db'
src=open('app.py',encoding='utf-8').read();css=re.search(r"<style>(.*?)</style>",src,re.S)[1];ns={}
for n in('ICON','CN','EN'):exec(re.search(rf'^{n}=.*$',src,re.M)[0],ns)   # same names and icons as the app
ICON,CN,EN=ns['ICON'],ns['CN'],ns['EN']
md=lambda s:f'{int(s[5:7])}월 {int(s[8:10])}일';hhmm=lambda s:f'{s[5:7]}/{s[8:10]} {s[11:16]}' if s else '-';card=lambda h:f'<div class="card">{h}</div>'
Z=status.load(DB);c=sqlite3.connect(f'file:{DB}?mode=ro',uri=True);c.row_factory=sqlite3.Row
def months(key,ms,body):
    ks=['전체']+ms;b=''.join(f'<button data-g="{key}" data-k="{k}" aria-pressed="{str(k=="전체").lower()}">{k if k=="전체" else f"{int(k[5:])}월"}</button>' for k in ks)
    return f'<div class="seg">{b}</div>'+''.join(f'<div data-p="{key}" data-k="{k}"{"" if k=="전체" else " hidden"}>{body(k)}</div>' for k in ks)
def collected():
    o=card(f'<p class="hero">{md(Z["day"])}<br><b>{Z["ok"]}/{len(Z["rows"])}</b> 수집 완료</p><p class="sub">날짜는 09:00 KST에 바뀜</p>')
    o+=f'<div class="st3"><div class="card"><span>11/01 이후 수집률</span><strong>{Z["fill"]:.1f}%</strong></div><div class="card"><span>전체 행</span><strong>{Z["total"]:,}</strong></div><div class="card"><span>market.db</span><strong>{os.path.getsize(DB)/1e6:.1f}MB</strong></div></div>'
    bad=[r for r in Z['rows'] if r['miss']]
    if bad:o+=card('<p class="ttl">누락</p>'+''.join(f'<div class="row a"><div><div class="nm">{X(r["n"])}</div><div class="sm">11/01 이후 {r["miss"]}일 없음{"" if r["back"] else ", 거래소가 과거 값을 제공하지 않음"}</div></div><span class="pill gy">{"재수집 가능" if r["back"] else "복구 불가"}</span></div>' for r in bad))
    def body(m):
        ix=[k for k,x in enumerate(Z['days']) if m=='전체' or x[:7]==m];D=[Z['days'][k] for k in ix]
        def item(r):
            g=[r['g'][k] for k in ix];no=g.count(False);heat=''.join(f'<i class="{"y" if v else "n" if r["back"] else "z"}" title="{x} {f"{r['h'][x]:,}행" if v else "없음"}"></i>' for x,v in zip(D,g))
            return f'<div class="row"><div class="ic">{ICON.get(r["n"],r["n"][:2])}</div><div><div class="nm">{X(r["n"])}</div><div class="sm">{X(r["src"])}<br>{hhmm(r["last"])} 저장</div></div><div class="ht">{heat}</div><div class="rt"><span class="pill {"ok" if not no else "no" if r["back"] else "gy"}">{len(D)-no}/{len(D)}일</span><div class="sm">{sum(r["h"].get(x,0) for x in D):,}행</div></div></div>'
        return card(f'<p class="ttl">일간 수집</p><p class="sub" style="margin:0 0 8px">{md(D[0])} ~ {md(D[-1])}, 1칸 = 1일</p>'+''.join(item(r) for r in Z['rows'])+'<p class="lg"><i class="y" style="margin-left:0"></i>수집<i class="n"></i>누락(재수집 가능)<i class="z"></i>누락(복구 불가)</p>')
    return o+months('m',sorted({x[:7] for x in Z['days']}),body)
def checks():
    t=c.execute('SELECT * FROM check_days ORDER BY date DESC').fetchone();L=c.execute('SELECT * FROM check_log ORDER BY date DESC,id').fetchall();k=lambda v:sum((r['verdict'] or '판단 대기')==v for r in L)
    o=card(f'<p class="hero">{md(t["date"])} 점검<br>이상 <b>{t["found"]}건</b></p><p class="sub">값 {t["checked"]}개를 이전 30일 변동폭과 비교, {hhmm(t["run_at"])} UTC 실행</p>')
    o+=f'<div class="st3"><div class="card"><span>11/01 이후 이상</span><strong>{len(L)}건</strong></div><div class="card"><span>수집 오류 의심</span><strong>{k("수집 오류 의심")}건</strong></div><div class="card"><span>판단 대기</span><strong>{k("판단 대기")}건</strong></div></div>'
    def item(r):
        v=r['verdict'] or '판단 대기';n=r['metric'] if r['kind']=='누락' else f"{r['asset']} {CN.get(r['metric'],r['metric'])}";sc='' if r['score'] is None else f" (평소 변동의 {abs(r['score']):.1f}배)"
        why=f'<div class="sm" style="color:#191f28;margin-top:3px">{X(r["reason"])}</div><div class="sm">{X(r["judged_by"])}</div>' if r['reason'] else ''
        return f'<div class="row a"><div><div class="nm">{X(n)}</div><div class="sm">{X(EN.get(r["source"],r["source"].capitalize()))}, {X(r["kind"])}{sc}</div>{why}</div><span class="pill {"no" if v=="수집 오류 의심" else "ok" if v in("실제 움직임","해결") else "gy"}">{X(v)}</span></div>'
    def body(m):
        V=[r for r in L if m=='전체' or r['date'][:7]==m];return ''.join(card(f'<p class="ttl">{md(d)} <span class="sm">{sum(r["date"]==d for r in V)}건</span></p>'+''.join(item(r) for r in V if r['date']==d)) for d in dict.fromkeys(r['date'] for r in V))
    return o+(months('c',sorted({r['date'][:7] for r in L}),body) if L else '')
def live():
    if not os.path.exists('live_sample.json'):return ''
    L=json.load(open('live_sample.json',encoding='utf-8'));R=[r for r in L['rows'] if 'err' not in r and r['trade']+r['book']];cell=lambda a,b,h='':f'<div class="rt {h}"><div class="sm">{a}</div><div class="nm">{b}</div></div>'
    return card(f'<p class="hero">거래소 연결 시험<br><b>{len(R)}/{len(L["rows"])}</b> 연결</p><p class="sub">{L["at"]} UTC, 30초 측정, DB에는 저장하지 않음</p>')+card('<p class="ttl">실시간 연결</p>'+''.join(f'<div class="row l"><div class="ic">{X(r["ex"][:2])}</div><div><div class="nm">{X(r["ex"])}</div><div class="sm">{X(r["what"])}</div></div>'+cell('체결/초',f'{r["trade"]/r["sec"]:.1f}')+cell('호가/초',f'{r["book"]/r["sec"]:.1f}')+cell('최대 공백',f'{r["gap"]:.1f}초','hm')+cell('하루 예상',f'{r["bytes"]/r["sec"]*86400/1e9:.1f}GB','hm')+'</div>' for r in R))
T=[(n,h) for n,h in(('수집 현황',collected()),('점검',checks()),('실시간',live())) if h]
page=f'''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>코인 데이터 수집</title><style>
@font-face{{font-family:Pretendard;src:url(Pretendard-Regular.woff2);font-weight:400;font-display:swap}}@font-face{{font-family:Pretendard;src:url(Pretendard-Bold.woff2);font-weight:700;font-display:swap}}
*{{box-sizing:border-box}}body{{margin:0;background:#f2f4f6;color:#191f28;font:400 16px/1.5 Pretendard,"Malgun Gothic","Apple SD Gothic Neo",sans-serif}}main{{max-width:920px;margin:0 auto;padding:28px 16px 64px}}p{{margin:0}}[hidden]{{display:none!important}}
{css}
.tabs{{display:flex;gap:18px;border-bottom:2px solid #e5e8eb;margin-bottom:18px}}.tabs button{{font-family:inherit;font-size:17px;font-weight:700;line-height:1.5;color:#191f28;background:none;border:0;border-bottom:2px solid transparent;margin-bottom:-2px;padding:8px 0;cursor:pointer}}.tabs button[aria-selected=true]{{color:#1b64da;border-color:#3182f6}}
.seg{{display:inline-flex;margin:4px 0 14px;border:1px solid #d1d6db;border-radius:16px;overflow:hidden;background:#fff}}.seg button{{font-family:inherit;font-size:14px;line-height:1.4;border:0;background:none;padding:6px 16px;cursor:pointer;color:#191f28}}.seg button[aria-pressed=true]{{background:#e8f3ff;color:#1b64da;font-weight:700}}button:focus-visible{{outline:2px solid #3182f6;outline-offset:2px}}
.top{{display:flex;justify-content:space-between;gap:12px;font-size:14px;color:#5f6b7a;margin-bottom:12px}}.top a{{color:#1b64da}}</style></head><body><main>
<div class="top"><span>{Z["day"]} 기준</span><a href="https://github.com/gyudong-0907/crypto-data-pipeline">코드와 설명</a></div>
<div class="tabs" role="tablist">{''.join(f'<button role="tab" id="t{i}" aria-controls="p{i}" aria-selected="{str(not i).lower()}">{n}</button>' for i,(n,_) in enumerate(T))}</div>
{''.join(f'<section role="tabpanel" id="p{i}" aria-labelledby="t{i}"{" hidden" if i else ""}>{h}</section>' for i,(_,h) in enumerate(T))}
</main><script>
const A=s=>[...document.querySelectorAll(s)];A('[role=tab]').forEach(b=>b.onclick=()=>{{A('[role=tab]').forEach(x=>x.setAttribute('aria-selected',x===b));A('[role=tabpanel]').forEach(p=>p.hidden=p.id!==b.getAttribute('aria-controls'))}});
A('.seg button').forEach(b=>b.onclick=()=>{{const g=b.dataset.g;A(`button[data-g=${{g}}]`).forEach(x=>x.setAttribute('aria-pressed',x===b));A(`[data-p=${{g}}]`).forEach(p=>p.hidden=p.dataset.k!==b.dataset.k)}});
</script></body></html>'''
os.makedirs(os.path.dirname(OUT) or '.',exist_ok=True);open(OUT,'w',encoding='utf-8').write(page)
try:   # only the characters on the page, so the fonts stay small
    from fontTools import subset
    for w in('Regular','Bold'):subset.main([f'static/Pretendard-{w}.ttf','--text='+''.join(sorted(set(page)-{'\n'})),'--flavor=woff2',f'--output-file={os.path.join(os.path.dirname(OUT),f"Pretendard-{w}.woff2")}'])
except ImportError:print('fontTools 또는 brotli가 없어 글꼴은 기본 글꼴로 표시')
print(OUT,f'{len(page)/1e3:.0f}KB',Z['day'])
