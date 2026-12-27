"""Collect everything for yesterday (UTC) in one go, retry what failed, and check the result. Days missed since 2026-11-01 are caught up where the sources allow it.
Run once a day between 09:05 and 21:00 Korean time: option open interest by strike and the vol surface exist only as live values.
usage: python daily.py            skips the work if yesterday is already complete
       python daily.py --force    collect again
       python daily.py --ai       also let Claude Code judge unusual values (needs the `claude` command, signed in)
       python daily.py --agent    the same, but Claude investigates by itself with read-only tools (look.py)
The check (check.py) runs last and in its own process, so a failing check cannot harm the collected data.
exit code 0 = complete, 1 = something is missing (see logs/daily.log)"""
import sqlite3,subprocess,sys,os,time,status
from datetime import datetime,timezone
os.chdir(os.path.dirname(os.path.abspath(__file__)));os.makedirs('logs',exist_ok=True)
LOG=open('logs/daily.log','a',encoding='utf-8')
def say(*a):
    s=' '.join(map(str,a));LOG.write(f'{datetime.now():%Y-%m-%d %H:%M:%S} {s}\n');LOG.flush()
    try:print(s,flush=True)
    except (UnicodeEncodeError,AttributeError,OSError):pass   # no console when started by the task scheduler
# live-only values first, then the rest; deriv.py needs the trades stored by products.py
STEPS=[('옵션 곡면·DVOL','options.py'),('옵션·선물 상품별 거래','products.py'),('가격·펀딩비·환율','backfill.py'),('미결제약정·청산·행사가별 옵션','deriv.py'),('거래소별 거래량·빈 날짜','fill.py',str(status.START))]
def run(name,*cmd):
    t=time.time()
    for k in range(3):
        try:
            p=subprocess.run([sys.executable,'-X','utf8',*cmd],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=1800);err=(p.stderr.strip() or p.stdout.strip())[-400:]
            if p.returncode==0:say('  완료',name,f'{time.time()-t:.0f}초');return True
        except subprocess.TimeoutExpired:err='30분 안에 끝나지 않음'
        say('  실패',name,f'({k+1}/3)',err)
        if k<2:time.sleep(20*(k+1))
    return False
def check():
    try:
        p=subprocess.run([sys.executable,'-X','utf8','check.py']+[x for x in('--ai','--agent') if x in sys.argv],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=1200)
        for l in p.stdout.splitlines():say('점검',l)
        if p.returncode:say('점검 실패(수집한 데이터에는 영향 없음)',(p.stderr.strip() or p.stdout.strip())[-300:])
    except subprocess.TimeoutExpired:say('점검 실패(수집한 데이터에는 영향 없음) 20분 안에 끝나지 않음')
def load():
    try:return status.load()
    except sqlite3.OperationalError as e:   # first run: no DB or tables yet
        if 'no such table' in str(e) or 'unable to open' in str(e):return dict(day='첫 실행',ok=0,rows=[dict(n='전체',ok=False)])
        raise
def main():
    Z=load();say('시작',Z['day'],f"{Z['ok']}/{len(Z['rows'])} 저장됨")
    if Z['ok']==len(Z['rows']) and '--force' not in sys.argv:say('이미 모두 저장되어 있어 수집은 건너뜀');check();return 0
    if datetime.now(timezone.utc).hour>=12:say('  주의: 밤 9시가 지나 행사가별 옵션 미결제약정과 변동성 곡면은 어제 값으로 인정되지 않음')
    good=[run(*s) for s in STEPS];Z=load();miss=[r['n'] for r in Z['rows'] if not r['ok']]
    say('결과',Z['day'],f"{Z['ok']}/{len(Z['rows'])}",'누락: '+', '.join(miss) if miss else '모두 저장됨');check();return 0 if all(good) and not miss else 1
if __name__=='__main__':
    try:sys.exit(main())
    except Exception as e:say('오류',repr(e));raise
