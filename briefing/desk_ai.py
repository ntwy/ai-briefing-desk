"""User-triggered text work. Windows pulls a single bounded task at a time."""
from datetime import datetime, timedelta
import hmac
import secrets

from flask import abort, current_app, jsonify, request

from . import edition, reader, writing
from .core import Invalid, UTC, audit, digest, now, pack, put, setting, tx

TABLES = {'reading':'reading_requests', 'edition':'edition_requests'}
MESSAGES = {
    'unavailable':'本机暂时找不到 Codex，请检查桌面应用和登录状态。',
    'signin':'请在 Windows 上用 ChatGPT 登录 Codex，然后手动重试。',
    'format':'本次回复没有通过格式或来源检查。旧稿仍在，可再试一次。',
    'timeout':'这次等得有点久，已停止接收结果。请检查网络后手动重试。',
    'busy':'Codex 暂时无法完成。请检查登录、连接和账户用量后重试。',
    'expired':'工作站中断了这次处理，原来的内容已保留。',
    'changed':'原文或稿件有更新，本轮结果已作废。请刷新后再试。',
}


def recent(db, key, seconds):
    stamp=setting(db,key)
    if not stamp:
        return False
    return datetime.fromisoformat(stamp) > datetime.now(UTC)-timedelta(seconds=seconds)


def online(db):
    return recent(db, 'desktop_seen', 65)


def expire(db):
    for table in TABLES.values():
        db.execute(f"""UPDATE {table} SET state='failed',error=?,finished=?,claim_hash=NULL
             WHERE state='running' AND lease_until<?""", (MESSAGES['expired'],now(),now()))
        # A pending request must not be sent days later if a laptop wakes up.
        cutoff=(datetime.now(UTC)-timedelta(minutes=30)).isoformat(timespec='seconds')
        extra=" AND channel='station'" if table=='edition_requests' else ''
        db.execute(f"""UPDATE {table} SET state='failed',error=?,finished=?,claim_hash=NULL
              WHERE state='ready' AND created<?"""+extra,(MESSAGES['expired'],now(),cutoff))


def claim(db):
    expire(db)
    if reader.paused(db):
        return None
    for family,table in (('edition','edition_requests'), ('reading','reading_requests')):
        where = " AND channel='station'" if family=='edition' else ''
        row=db.execute(f"SELECT * FROM {table} WHERE state='ready'"+where+
                       " ORDER BY CASE WHEN action='guide' THEN 1 ELSE 0 END,id LIMIT 1").fetchone()
        if not row:
            continue
        try:
            if family=='reading':
                reader.current(db,row)
                task=reader.unpack(row)
            else:
                edition.mutable(db,row['issue'],row['version'])
                if row['source_hash']!=edition.source_hash(db,row['issue']):
                    raise Invalid('来源已变更')
                task=edition.unpack_job(row)
        except Invalid:
            db.execute(f"UPDATE {table} SET state='outdated',error=?,finished=? WHERE id=?",
                       (MESSAGES['changed'],now(),row['id']))
            continue
        lease=secrets.token_urlsafe(32)
        until=(datetime.now(UTC)+timedelta(minutes=9)).isoformat(timespec='seconds')
        db.execute(f"""UPDATE {table} SET state='running',claim_hash=?,lease_until=? WHERE id=?""",
                   (digest(lease),until,row['id']))
        return dict(family=family,lease=lease,task=task)
    return None


def leased(db, family, jid, lease):
    if (not isinstance(family,str) or family not in TABLES or type(jid) is not int
            or not isinstance(lease,str) or not 35<=len(lease)<=64):
        return None
    row=db.execute(f"SELECT * FROM {TABLES[family]} WHERE id=?", (jid,)).fetchone()
    if (not row or row['state']!='running' or not row['claim_hash'] or row['lease_until']<now()
            or not hmac.compare_digest(row['claim_hash'],digest(lease)) or reader.paused(db)):
        return None
    return row


def finish(db, body):
    family, jid, lease=body.get('family'),body.get('id'),body.get('lease')
    row=leased(db,family,jid,lease)
    if not row:
        return False
    code=body.get('error')
    if not code:
        db.execute('SAVEPOINT deliver_reply')
        try:
            result=body.get('result')
            if len(pack(result).encode('utf-8'))>450000:
                raise Invalid('结果超出限制')
            if family=='reading':
                reader.finish(db,row,result)
            else:
                edition.complete(db,jid,result,'station',lease)
        except (Invalid,TypeError,RecursionError,UnicodeError,OverflowError):
            db.execute('ROLLBACK TO deliver_reply')
            code='format'
        finally:
            db.execute('RELEASE deliver_reply')
        if not code:
            return True
    if not isinstance(code,str) or code not in MESSAGES:
        code='busy'
    db.execute(f"UPDATE {TABLES[family]} SET state='failed',error=?,finished=?,claim_hash=NULL WHERE id=?",
               (MESSAGES[code],now(),jid))
    audit(db,'AI 任务未完成',jid, family+' '+code)
    return False


def stop_all(db):
    for table in TABLES.values():
        where=" AND channel='station'" if table=='edition_requests' else ''
        db.execute(f"UPDATE {table} SET state='cancelled',finished=?,claim_hash=NULL WHERE state IN ('ready','running')"+where,(now(),))


def register(app, db):
    @app.post('/api/desk/<action>')
    def desktop_task(action):
        if not current_app.config.get('EDITION_STATION'):
            abort(404)
        data=request.get_json()
        if not isinstance(data,dict):
            raise Invalid('请提供有效请求')
        c=db()
        with tx(c):
            if action=='presence':
                if not recent(c,'reading_seen',10):
                    # A disconnected workstation cannot expire its own lease.
                    expire(c)
                    put(c,'reading_seen',now())
                return jsonify(online=online(c),paused=reader.paused(c))
            if not recent(c,'desktop_seen',15):
                put(c,'desktop_seen',now())
            if action=='next':
                return jsonify(task=claim(c),open=recent(c,'reading_seen',150))
            if action=='check':
                return jsonify(active=bool(leased(c,data.get('family'),data.get('id'),data.get('lease'))))
            if action=='finish':
                return jsonify(accepted=finish(c,data))
            abort(404)
