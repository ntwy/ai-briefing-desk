from __future__ import annotations
import os, json, hashlib, sqlite3, re, secrets, contextlib
from datetime import datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
BJ = ZoneInfo("Asia/Shanghai")
UTC = timezone.utc
CATS = {"release": "发布", "review": "测评", "guide": "技巧教程", "forecast": "预测"}
FIELDS = {
    "release": ["公司", "版本", "具体变化", "开放范围", "价格", "发布日期", "生效日期"],
    "review": ["独立或厂商", "模型版本", "测试任务", "指标与结果", "环境", "局限"],
    "guide": ["适用版本", "操作步骤", "预期效果", "复现情况"],
    "forecast": ["人物原话与出处", "意图假设", "其他解释", "我的判断", "验证期限", "复盘"],
}
TIMES = "08:00,13:00,20:00"
class Invalid(ValueError):
    pass

def data_dir():
    return Path(os.environ.get('BRIEF_DATA') or ROOT / 'data').resolve()

def now():
    return datetime.now(UTC).isoformat(timespec="seconds")

def today():
    return datetime.now(BJ).date().isoformat()

def bj(s, fmt="%m-%d %H:%M"):
    if not s:
        return "—"
    return datetime.fromisoformat(s).astimezone(BJ).strftime(fmt)

def slots(clock, ref=None, ahead=True):
    ref = (ref or datetime.now(BJ)).astimezone(BJ)
    times = [x.strip() for x in clock.replace('，',',').split(',')]
    if len(times)!=3 or len(set(times))!=3 or not all(re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',t) for t in times):
        raise Invalid("请设置三个不同的北京时间，例如 08:00,13:00,20:00")
    seq = [ref.replace(hour=int(t[:2]),minute=int(t[3:]),second=0,microsecond=0)+timedelta(days=day)
           for day in (-1,0,1) for t in sorted(times)]
    return [dt for dt in seq if dt>ref][:3] if ahead else max(dt for dt in seq if dt<=ref)

def digest(s):
    return hashlib.sha256(s if isinstance(s,bytes) else s.encode('utf8')).hexdigest()

def pack(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':'),sort_keys=True)

def connect(path=None):
    if path is None:
        data_dir().mkdir(mode=0o700,parents=True,exist_ok=True)
        path=data_dir()/'briefing.sqlite'
    c=sqlite3.connect(path,timeout=15, isolation_level=None)
    c.row_factory=sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA busy_timeout=15000")
    c.execute("PRAGMA trusted_schema=OFF")
    c.execute("PRAGMA synchronous=FULL")
    return c

@contextlib.contextmanager
def tx(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise

def setting(db,key,default=''):
    r=db.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone()
    return r[0] if r else default

def put(db,key,value):
    db.execute('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,str(value)))

def audit(db,action,target,detail=""):
    db.execute('INSERT INTO audit(at,action,target,detail) VALUES (?,?,?,?)',(now(),action,str(target),str(detail)[:400]))

def init(db):
    db.execute("PRAGMA journal_mode=WAL")
    migrations=sorted((ROOT/'migrations').glob('[0-9][0-9][0-9]_*.sql'))
    version=db.execute('PRAGMA user_version').fetchone()[0]
    if version>len(migrations):
        raise RuntimeError("数据库比程序新，拒绝降级打开")
    for i,path in enumerate(migrations,1):
        if version<i:
            assert i==int(path.name[:3])
            db.executescript("BEGIN IMMEDIATE;\n"+path.read_text(encoding='utf-8')+f"\nPRAGMA user_version={i};\nCOMMIT;")
    with tx(db):
        for key,value in [('clock',TIMES),('paused','0'),('watch','OpenAI,sama,thsottiaux'),('csrf',secrets.token_urlsafe(32))]:
            db.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',(key,value))

@contextlib.contextmanager
def mutex(name):
    """Process lock. OS releases the lock on crash, including Windows."""
    data_dir().mkdir(parents=True,exist_ok=True)
    with (data_dir()/(name+'.lock')).open('a+b') as fh:
        try:
            if os.name=='nt':
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(fh,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:
            raise Invalid('任务正在进行，已跳过重复执行') from exc
        yield
