"""Versioned editorial decisions and idempotent offline production leases."""
from .core import *

def issue(db,iid):
    i=db.execute('SELECT * FROM issues WHERE id=?',(iid,)).fetchone()
    if not i:
        raise Invalid('稿件不存在')
    return i

def reading_note(db,eid):
    row=db.execute("""SELECT s.value FROM items i JOIN sources p ON p.id=i.source_id
               JOIN settings s ON s.key='lead:'||i.content_hash AND json_extract(s.value,'$.url')=i.url
               WHERE i.event_id=? AND i.withdrawn=0 ORDER BY p.priority DESC,i.id LIMIT 1""",(eid,)).fetchone()
    return json.loads(row[0]) if row else None

def associated(db,iid):
    return db.execute('''SELECT e.*,ie.pos FROM events e JOIN issue_events ie ON ie.event=e.id
        WHERE ie.issue=? ORDER BY ie.pos''',(iid,)).fetchall()

def payload(db,iid):
    i=issue(db,iid)
    data={k:i[k] for k in ('id','day','version','title','script','viewpoint','caption','mode')}
    data['topics']=[]
    for e in associated(db,iid):
        links=db.execute('''SELECT i.url,i.title,s.name FROM items i JOIN sources s ON s.id=i.source_id
                             WHERE i.event_id=? AND i.withdrawn=0 ORDER BY s.priority DESC,i.id''',(e['id'],)).fetchall()
        sources=[dict(row) for row in links]
        # Only human-verified post links may appear as additional citations. No raw PNGs, notes or handles from the watchlist.
        if sources:
            for p in db.execute("""SELECT p.author,p.url,p.posted FROM posts p JOIN post_links l ON l.post=p.id
                        WHERE l.event=? AND p.state='本人已核对'
                        AND EXISTS(SELECT 1 FROM shots WHERE post=p.id AND state='本人已核对') ORDER BY p.id""",(e['id'],)):
                if p['url'] not in {r['url'] for r in sources}:
                    sources.append(dict(url=p['url'],name='X · @'+p['author'],title='原帖 · '+bj(p['posted'],'%Y-%m-%d %H:%M')+' 北京时间'))
        data['topics'].append(dict(event=e['id'],revision=e['revision'],title=e['title'],sources=sources))
    from .edition import project
    return project(db, data)

def record(db,iid,why):
    i=issue(db,iid)
    db.execute('INSERT INTO issue_history(issue,version,at,stage,snapshot,reason) VALUES(?,?,?,?,?,?)',
               (iid,i['version'],now(),i['stage'],pack(payload(db,iid)),why))
    audit(db,why,iid,'第 '+str(i['version'])+' 版')

def invalidate(db,iid,why):
    i=issue(db,iid)
    if i['stage']=='已跳过':
        return
    db.execute("""UPDATE jobs SET state='已失效',lease=NULL,lease_until=NULL
                WHERE issue=? AND state IN ('待领取','制作中','待审片','审片通过')""",(iid,))
    db.execute("""UPDATE issues SET stage='草稿',version=version+1,approved_at=NULL,approved_hash=NULL,
                 review_note='',updated=? WHERE id=?""",(now(),iid))
    record(db,iid,why)
    from .edition import record as record_edition
    record_edition(db, iid, why)

def guard(i,version):
    if str(i['version'])!=str(version):
        raise Invalid('稿件版本已有变化，请刷新并核对最新内容')

def add_topic(db,eid,day=None):
    day=day or today()
    e=db.execute('SELECT * FROM events WHERE id=?',(eid,)).fetchone()
    if not e or e['archived']:
        raise Invalid('请先恢复或选择有效选题')
    i=db.execute("SELECT * FROM issues WHERE day=?",(day,)).fetchone()
    if i is not None:
        if i['stage']!='草稿':
            raise Invalid('今日已有决定。请先回到稿件，撤回确认或恢复草稿')
        from .edition import row as edition_row
        if edition_row(db, i['id']):
            raise Invalid('本期已经在多选编排，请刷新选题台再操作')
        current=associated(db,i['id'])
        if any(a['id']==eid for a in current):
            return i['id']
        if len(current)>=3:
            raise Invalid('每天一条主线，最多再加两条快讯')
        iid=i['id']
        pos=len(current)
    else:
        note=reading_note(db,eid)
        original=note and db.execute('SELECT 1 FROM items WHERE event_id=? AND title=? AND url=?',(eid,e['title'],note['url'])).fetchone()
        heading=note['heading'] if original else e['title']
        iid=db.execute("""INSERT INTO issues(day,stage,title,updated) VALUES(?,'草稿',?,?)""",
                       (day,heading[:140],now())).lastrowid
        pos=0
    db.execute("INSERT INTO issue_events VALUES(?,?,?)",(iid,eid,pos))
    if pos:
        invalidate(db,iid,'追加快讯')
    else:
        record(db,iid,'新建今日草稿')
    return iid

def rearrange(db,iid,version,eid,op):
    i=issue(db,iid)
    guard(i,version)
    if i['stage']!='草稿':
        raise Invalid('请先恢复到草稿')
    seq=[e['id'] for e in associated(db,iid)]
    if eid not in seq:
        raise Invalid('选题不在此稿件内')
    seq.remove(eid)
    if op=='main':
        seq.insert(0,eid)
    db.execute('DELETE FROM issue_events WHERE issue=?',(iid,))
    db.executemany('INSERT INTO issue_events VALUES(?,?,?)',[(iid,e,pos) for pos,e in enumerate(seq)])
    invalidate(db,iid,'调整主线与快讯')

def save(db,iid,version,form):
    i=issue(db,iid);guard(i,version)
    if i['stage']!='草稿':
        raise Invalid("此版已锁定，先恢复为草稿再修改")
    vals=[]
    for key,lim in [('title',140),('script',3000),('viewpoint',650),('caption',600)]:
        v=(form.get(key) or '').strip()
        if len(v)>lim:
            raise Invalid(f'有字段超过 {lim} 字限制')
        vals.append(v)
    mode=form.get('mode','video')
    if mode not in ('video','cards'):
        raise Invalid('未知的制作形式')
    db.execute("UPDATE issues SET title=?,script=?,viewpoint=?,caption=?,mode=? WHERE id=?",(*vals,mode,iid))
    invalidate(db,iid,'手动保存')

def approve(db,iid,version,proof):
    i=issue(db,iid);guard(i,version)
    from .edition import row as edition_row
    if edition_row(db,iid):
        raise Invalid('多选编排目前只开放定稿，不会启动视频制作')
    from .reader import choice
    if any(choice(db,e)['verdict']=='wrong' for e in associated(db,iid)):
        raise Invalid('请移除标记错误的选题')
    if i['stage']!='草稿':
        raise Invalid('仅可确认草稿')
    data=payload(db,iid)
    h=digest(pack(data))
    if not secrets.compare_digest(h,str(proof)):
        raise Invalid('来源或稿件已改变，请重读后确认')
    if not data['title'] or not data['script'] or not data['topics']:
        raise Invalid('请补齐标题、正文和主线来源')
    if any(not t['sources'] for t in data['topics']):
        raise Invalid('有选题缺少有效来源')
    if any(len(t['sources'])>50 for t in data['topics']):
        raise Invalid('单条选题的来源超出工作站限制，请先拆分或整理')
    used = {t['event'] for t in data['topics']}
    if any(e['needs_review'] for e in associated(db,iid) if e['id'] in used):
        raise Invalid('来源有变化，请先逐条复核并保存')
    if not i['caption']:
        raise Invalid('请补充图文配文，建议 100–180 字')
    stamp=now()
    db.execute("UPDATE issues SET stage='待领取',approved_at=?,approved_hash=?,updated=? WHERE id=?",(stamp,h,stamp,iid))
    db.execute("INSERT INTO jobs(issue,version,state,payload,approved_hash,created) VALUES(?,?,'待领取',?,?,?)",
               (iid,version,pack(data),h,stamp))
    record(db,iid,'本人确认制作')

def skip(db,iid=None,version=None):
    if iid is None:
        if db.execute("SELECT id FROM issues WHERE day=?",(today(),)).fetchone():
            raise Invalid('今天已有稿件，请回到对应稿件操作')
        iid=db.execute("INSERT INTO issues(day,stage,updated) VALUES(?,'已跳过',?)",(today(),now())).lastrowid
    else:
        guard(issue(db,iid),version)
        invalidate(db,iid,'取消制作')
        db.execute("UPDATE issues SET stage='已跳过',updated=? WHERE id=?",(now(),iid))
    record(db,iid,'今日跳过，不发布')

def reopen(db,iid,version):
    i=issue(db,iid);guard(i,version)
    if i['stage']=='已跳过':
        db.execute("UPDATE issues SET stage='草稿' WHERE id=?",(iid,))
    invalidate(db,iid,'恢复草稿，原确认失效')

def review(db,iid,version,passed,note):
    i=issue(db,iid);guard(i,version)
    if i['stage']!='待审片':
        raise Invalid('尚无可审阅的成品')
    if passed:
        db.execute("UPDATE issues SET stage='审片通过',review_note=?,updated=? WHERE id=?",(note[:500],now(),iid))
        db.execute("UPDATE jobs SET state='审片通过' WHERE issue=? AND version=?",(iid,version))
        record(db,iid,'审片通过，仅供手动导出')
    else:
        invalidate(db,iid,'审片退回')
        db.execute("UPDATE issues SET review_note=? WHERE id=?",(note[:500],iid))

def claim(db,client):
    if not re.fullmatch(r'[A-Za-z0-9_-]{8,64}',client or ''):
        raise Invalid('客户端标识无效')
    stamp=now()
    job=db.execute("""SELECT j.* FROM jobs j JOIN issues i ON i.id=j.issue AND i.version=j.version
                 WHERE i.approved_hash=j.approved_hash AND i.stage IN ('待领取','制作中')
                 AND (j.state='待领取' OR (j.state='制作中' AND (j.client=? OR j.lease_until<?)))
                 ORDER BY (j.client=?) DESC,j.id LIMIT 1""",(client,stamp,client)).fetchone()
    if not job:
        return None
    if digest(job['payload'])!=job['approved_hash'] or digest(pack(payload(db,job['issue'])))!=job['approved_hash']:
        invalidate(db,job['issue'],'稿件校验失败')
        return None
    lease=job['lease'] if job['client']==client and job['lease'] else secrets.token_urlsafe(24)
    expire=(datetime.now(UTC)+timedelta(minutes=60)).isoformat(timespec='seconds')
    db.execute("UPDATE jobs SET state='制作中',lease=?,client=?,lease_until=? WHERE id=?",(lease,client,expire,job['id']))
    db.execute("UPDATE issues SET stage='制作中' WHERE id=?",(job['issue'],))
    return dict(job=job['id'],lease=lease,hash=job['approved_hash'],payload=json.loads(job['payload']))

def recheck(db,jid,lease):
    j=db.execute("SELECT * FROM jobs WHERE id=?",(jid,)).fetchone()
    if not j or j['state']!='制作中' or not j['lease'] or not secrets.compare_digest(j['lease'].encode(),str(lease).encode()):
        raise Invalid('本次制作已撤销或转交给其他工作站')
    i=issue(db,j['issue'])
    if (i['stage']!='制作中' or i['version']!=j['version'] or i['approved_hash']!=j['approved_hash']
        or j['lease_until']<now() or digest(pack(payload(db,i['id'])))!=j['approved_hash']):
        raise Invalid('授权已变更或过期，请重新领取并核对')
    return j

def finish(db,jid,lease,result):
    j=db.execute("SELECT * FROM jobs WHERE id=?",(jid,)).fetchone()
    if not j or not j['lease'] or not secrets.compare_digest(j['lease'].encode(),str(lease).encode()):
        raise Invalid('制作凭证已失效，请丢弃未确认的结果')
    if j['state'] in ('待审片','审片通过'):
        if j['result']==pack(result):
            return
        raise Invalid('任务已经交付')
    i=issue(db,j['issue'])
    recheck(db,jid,lease)
    if not isinstance(result,dict) or result.get('hash')!=j['approved_hash'] or len(pack(result))>8000:
        raise Invalid('交付清单无法匹配已确认稿件')
    if not re.fullmatch(r'[a-f0-9]{64}',str(result.get('manifest',''))):
        raise Invalid('制作清单缺少 SHA-256')
    if i['mode']=='video' and not (type(result.get('seconds')) in (float,int) and 0<result['seconds']<180):
        raise Invalid('成片时长必须大于 0 秒且小于 180 秒')
    db.execute("UPDATE jobs SET state='待审片',result=? WHERE id=?",(pack(result),jid))
    db.execute("UPDATE issues SET stage='待审片',updated=? WHERE id=?",(now(),i['id']))
    record(db,i['id'],'Windows 已导出，等待本人审阅')
