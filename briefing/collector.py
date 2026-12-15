import io,time,calendar,logging,socket,ssl,re,html
import xml.etree.ElementTree as ET
from urllib.parse import urljoin
from contextlib import closing
import feedparser
from .core import *
from .events import POST_RX,store_item,retract
from .safeurl import normalize,fetch,FetchError,reason

def iso(t):
    if not t:
        return None
    try:
        return datetime.fromtimestamp(calendar.timegm(t),UTC).isoformat(timespec="seconds")
    except (ValueError,OverflowError,OSError,TypeError):
        return None

def plain(s,limit=1600):
    s=re.sub(r'(?is)<(script|style|noscript)\b[^>]*>.*?</\1\s*>',' ',str(s or '')[:120000])
    s=re.sub(r'(?s)<[^>]{0,2000}>',' ',s)
    return re.sub(r'\s+',' ',html.unescape(s)).strip()[:limit]

def parse(body,url):
    if not body or re.search(br'<!\s*ENTITY\b',body,re.I) or b'\x00' in body[:256]:
        raise Invalid("空内容或不安全的 XML 声明")
    # BytesIO forces parser to treat input as bytes, never as a URL or path.
    feed=feedparser.parse(io.BytesIO(body),resolve_relative_uris=False,sanitize_html=False)
    if not feed.version or (feed.bozo and not feed.entries):
        raise Invalid('不是可读的 RSS / Atom，可能是普通网页或验证页')
    results=[];dead=[]; skipped=0
    if b'deleted-entry' in body:
        try:
            for node in ET.fromstring(body).iter('{http://purl.org/atompub/tombstones/1.0}deleted-entry'):
                if node.get('ref'):
                    dead.append(digest(node.get('ref')))
        except ET.ParseError:
            pass
    for e in feed.entries[:3000]:
        title=plain(e.get('title',''),360)
        link=e.get('link') or next((x.get('href') for x in e.get('links',[]) if x.get('rel')=='alternate'),None)
        if not link or not title:
            skipped+=1
            continue
        try:
            norm=normalize(urljoin(url,link),article=True)
        except (Invalid,ValueError):
            skipped+=1
            continue
        raw=e.get('summary','') or ''
        contents=' '.join(str(c.get('value',''))[:64000] for c in e.get('content',[])[:3])
        raw_links=(raw[:64000]+' '+contents+' '+norm)
        posts=list(dict.fromkeys(m.group(0) for m in POST_RX.finditer(html.unescape(raw_links))))[:12]
        # Do not promote Atom updated to published. An absent first publication stays null.
        results.append(dict(uid=digest(str(e.get('id') or norm)),url=norm,title=title,
            excerpt=plain(raw or contents,1200),published=iso(e.get('published_parsed')),
            modified=iso(dict.get(e,'updated_parsed')),posts=posts))
    if not results and skipped:
        raise Invalid('没有可追溯的 HTTPS 文章链接')
    return results,dead,skipped

def ingest(db,s,parsed,stamp,first_limit=8):
    entries,dead,skipped=parsed
    stats=dict(added=0,repeats=0,changed=0,skipped=skipped)
    prior=dict(db.execute('SELECT uid,status FROM feed_index WHERE source_id=?',(s['id'],)).fetchall())
    if all(e['published'] or e['modified'] for e in entries):
        entries=sorted(entries,key=lambda x:x['published'] or x['modified'],reverse=True)
    latest=max((e['published'] for e in entries if e['published']),default=None)
    limit=first_limit if not s['last_ok'] else 40
    new_count=0;pending=[]
    for e in entries:
        uid=e['uid']
        if prior.get(uid)==0:
            stats['skipped']+=1
            continue
        if uid not in prior and new_count>=limit:
            if not s['last_ok']:
                pending.append((s['id'],uid,0))
            stats['skipped']+=1
            continue
        outcome=store_item(db,s,e,stamp)
        stats[outcome]+=1
        if uid not in prior:
            pending.append((s['id'],uid,1)); prior[uid]=1
            new_count+=1
    db.executemany('INSERT OR IGNORE INTO feed_index VALUES(?,?,?)',pending)
    for uid in dead:
        stats['changed']+=retract(db,s['id'],uid,stamp)
    return stats,latest

def collect_one(db,run_id,s,force=False,transport=fetch):
    begin=time.monotonic()
    db.execute('UPDATE sources SET last_try=? WHERE id=?',(now(),s['id']))
    code=0; msg=''; parsed=None; r=None;ok=False
    for attempt in range(2):
        try:
            r=transport(s['url'],None if force else s['etag'],None if force else s['modified'],s['final_url'])
            code=r['code']
            if code==304 and not s['last_ok']:
                raise Invalid("首次采集返回 304，缺少基线")
            if code!=304:
                parsed=parse(r['body'],r['url'])
            ok=True; msg=''
            break
        except Exception as e:
            code=getattr(e,'code',code)
            msg=reason(e)
            if not attempt and (getattr(e,'retry',False) or isinstance(e,(TimeoutError,ConnectionError))):
                time.sleep(1.5)
            else:
                break
    stamp=now()
    stats=dict(added=0,repeats=0,changed=0,skipped=0)
    with tx(db):
        live=db.execute("SELECT * FROM sources WHERE id=?",(s['id'],)).fetchone()
        if live['url']!=s['url'] or live['removed'] or not live['enabled']:
            ok=False; msg="采集中配置已变更，结果已丢弃"
        if ok:
            latest=None
            if parsed is not None:
                stats,latest=ingest(db,live,parsed,stamp)
            db.execute("""UPDATE sources SET last_ok=?,latest=coalesce(?,latest),etag=?,modified=?,final_url=? WHERE id=?""",
                       (stamp,latest,r['etag'] if code!=304 else s['etag'],r['modified'] if code!=304 else s['modified'],r['url'],s['id']))
        state='失败' if not ok else ('有新增' if stats['added'] else ('有更正' if stats['changed'] else '无新增'))
        counts=tuple(stats[k] for k in ('added','repeats','changed','skipped'))
        db.execute('''UPDATE sources SET last_state=?,last_added=?,last_repeat=?,last_changed=?,last_skipped=?,error=? WHERE id=?''',
                   (state,*counts,msg,s['id']))
        db.execute('''INSERT INTO checks(run_id,source_id,state,code,added,repeats,changed,skipped,detail,elapsed)
                      VALUES(?,?,?,?,?,?,?,?,?,?)''',
                   (run_id,s['id'],state,code,*counts,msg,int(1000*(time.monotonic()-begin))))
    return dict(source=s['id'],name=s['name'],state=state,http=code,**stats,error=msg)

def collect(db,source=None,force=False,why='手动补采',slot=None,log=True,transport=fetch):
    with mutex('collector'):
        if slot and setting(db,'slot')==slot:
            return []
        with tx(db):
            db.execute("UPDATE runs SET status='中断',ended=? WHERE ended IS NULL",(now(),))
            rid=db.execute('INSERT INTO runs(started,reason,slot) VALUES(?,?,?)',(now(),why,slot)).lastrowid
        rows=db.execute('''SELECT * FROM sources WHERE removed=0 AND enabled=1 AND (? IS NULL OR id=?)
                           ORDER BY priority DESC,id''',(source,source)).fetchall()
        checks=[]
        for s in rows:
            try:
                entry=collect_one(db,rid,s,force,transport)
            except Exception as ex:
                msg=reason(ex)
                with tx(db):
                    db.execute("UPDATE sources SET last_state='失败',error=?,last_added=0,last_repeat=0,last_changed=0 WHERE id=?",(msg,s['id']))
                    db.execute("INSERT INTO checks(run_id,source_id,state,code,added,repeats,changed,skipped,detail,elapsed) VALUES(?,?,'失败',0,0,0,0,0,?,0)",(rid,s['id'],msg))
                entry=dict(source=s['id'],name=s['name'],state='失败',error=msg)
            checks.append(entry)
            if log:
                print(pack(entry),flush=True)
        with tx(db):
            db.execute("UPDATE runs SET status=?,ended=? WHERE id=?",
                       ('部分失败' if any(c['state']=='失败' for c in checks) else '完成',now(),rid))
            if slot:
                put(db,'slot',slot)
        return checks

def tick(db):
    if setting(db,'paused')=='1':
        return
    due=slots(setting(db,'clock',TIMES),ahead=False).isoformat()
    req=db.execute("SELECT * FROM service_requests WHERE type='collect' AND status='排队中' ORDER BY id LIMIT 1").fetchone()
    if req:
        collect(db,source=req['source_id'],why='网页补采')
        db.execute("UPDATE service_requests SET status='已完成',finished=? WHERE id=?",(now(),req['id']))
    if setting(db,'slot')!=due:
        collect(db,why='定时或补漏',slot=due)
