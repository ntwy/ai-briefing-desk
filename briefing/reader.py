"""Optional checks, private judgments and source-bound Chinese reading aids."""
import json
import re
import secrets

from . import writing
from .core import Invalid, audit, digest, now, pack, put, setting
from .events import get_event

VERDICTS = {'confirmed':'确认', 'unclear':'无法核对', 'wrong':'错误'}
READING = {'guide':'中文导读', 'analyze':'中文分析'}
FIELDS = ('heading','intro','translation','check')
DEEP = ('summary','impact','limit','example')


def paused(db):
    return setting(db,'model_stop')=='1' or setting(db,'desktop_paused')=='1'


def choice(db, event):
    row = db.execute('SELECT * FROM editorial_choices WHERE event=? AND revision=?',
                     (event['id'], event['revision'])).fetchone()
    c = dict(row) if row else {'verdict':'', 'share':0}
    c['note_hash'] = digest(pack([event['personal'], c['share'], event['revision']]))
    return c


def edit(db, eid, action, form):
    from . import editor
    e = get_event(db, eid)
    if str(e['revision']) != form.get('revision'):
        raise Invalid('原文刚有更新，请刷新后再保存')
    old = choice(db, e)
    verdict, share = old['verdict'], old['share']
    invalidate = False
    if action=='check':
        value = form.get('verdict')
        if value not in VERDICTS or form.get('previous') != verdict:
            raise Invalid('核对状态已变化，请刷新后再试')
        verdict = '' if verdict==value else value
        invalidate = (verdict or 'confirmed') != (old['verdict'] or 'confirmed')
        if verdict == 'confirmed':
            db.execute('UPDATE events SET needs_review=0 WHERE id=?', (eid,))
        audit(db, '核对原文', eid, VERDICTS.get(verdict, '撤销标记'))
    elif action=='opinion':
        if form.get('note_hash') != old['note_hash']:
            raise Invalid('你在其他页面改过这段判断。请保留手头的文字，刷新后再合并。')
        note = writing.text(form.get('personal',''), 3000, optional=True)
        share = int(bool(note) and form.get('share')=='yes')
        if share and len(note)>800:
            raise Invalid('交给 AI 的判断请精简到 800 字内，或选择仅自己可见')
        if (note,share) != (e['personal'],old['share']):
            db.execute('UPDATE events SET personal=? WHERE id=?', (note, eid))
            invalidate = bool(share or old['share'])
            audit(db, '保存个人判断', eid, '写稿可参考' if share else '仅本人')
    else:
        raise Invalid('不支持的编辑操作')
    db.execute("""INSERT INTO editorial_choices(event,revision,verdict,share,updated) VALUES(?,?,?,?,?)
                  ON CONFLICT(event,revision) DO UPDATE SET verdict=excluded.verdict,
                  share=excluded.share,updated=excluded.updated""", (eid,e['revision'],verdict,share,now()))
    if invalidate:
        # Keep every draft. Reject older responses, and any obsolete production authorization.
        for link in db.execute("""SELECT ie.issue,d.step,i.stage FROM issue_events ie JOIN issues i ON ie.issue=i.id
                                  LEFT JOIN editions d ON d.issue=ie.issue WHERE ie.event=?""", (eid,)).fetchall():
            if link['step'] or verdict=='wrong' and link['stage'] in ('待领取','制作中'):
                editor.invalidate(db, link['issue'], '核对标记或授权给写稿的观点有变化')
    return choice(db, get_event(db, eid))


def material(item):
    return dict(id='R'+str(item['id']), event=item['event_id'], name=item['name'],
                title=item['title'], excerpt=item['excerpt'][:1200], published=item['published'])


def lookup(db, rid):
    if not isinstance(rid,str) or not re.fullmatch(r'R[1-9][0-9]{0,11}', rid):
        raise Invalid('来源编号不正确')
    return db.execute("""SELECT i.*,s.name FROM items i JOIN sources s ON s.id=i.source_id
                         WHERE i.id=? AND NOT i.withdrawn AND NOT s.removed""", (int(rid[1:]),)).fetchone()


def fingerprint(item):
    return digest(pack([item['content_hash'], item['url'], item['event_id'], item['published']]))


def has_guide(db, item):
    note = setting(db, 'lead:'+item['content_hash'])
    return bool(note and json.loads(note).get('url')==item['url'])


def unpack(job):
    data = json.loads(job['body'])
    return dict(id=job['id'], action=job['action'], nonce=job['nonce'], input={'sources':data['sources']})


def active(db):
    return db.execute("""SELECT * FROM reading_requests WHERE state IN ('ready','running')
                         ORDER BY id""").fetchall()


def queue(db, action, ids=(), eid=None, refresh=False):
    if action not in READING:
        raise Invalid('未知的阅读请求')
    if paused(db):
        raise Invalid('AI 处理已暂停，请在运行页检查')
    revision = None
    if eid is not None:
        e = get_event(db, eid)
        revision = e['revision']
        ids = ['R'+str(x['id']) for x in db.execute("""SELECT i.id FROM items i JOIN sources s
                ON i.source_id=s.id WHERE i.event_id=? AND NOT i.withdrawn AND NOT s.removed
                ORDER BY s.priority DESC,i.id LIMIT 6""", (eid,))]
    if (not ids or len(ids)>15 or action=='analyze' and eid is None):
        raise Invalid('请选择有原文的选题，每次最多处理本页的 15 条导读')
    jobs = active(db)
    if len(jobs)>=12:
        raise Invalid('已有多批任务在排队，请稍后再试')
    occupied=set()
    for j in jobs:
        if j['action']==action:
            occupied.update(x['id'] for x in unpack(j)['input']['sources'])
    sources, hashes = [], {}
    for rid in dict.fromkeys(ids):
        item = lookup(db, rid)
        if not item or (action=='guide' and not refresh and has_guide(db, item)):
            continue
        if rid in occupied:
            if action=='analyze':
                raise Invalid('这条选题已经在分析中')
            continue
        sources.append(material(item))
        hashes[rid] = fingerprint(item)
    if not sources:
        raise Invalid('资料已有导读、已排队，或原文已撤回，请刷新查看')
    jid = db.execute("""INSERT INTO reading_requests(action,event,revision,nonce,body,state,created)
                    VALUES(?,?,?,?,?,'ready',?)""", (action,eid,revision,secrets.token_hex(12),
                    pack(dict(sources=sources, hashes=hashes)),now())).lastrowid
    audit(db, '申请'+READING[action], jid, str(len(sources))+' 条公开摘要')
    return jid


def schema(action):
    string = {'type':'string'}
    obj = writing.obj
    if action=='guide':
        return obj({'request':string, 'guides':writing.array(obj({k:string for k in ('id',*FIELDS)}))})
    if action=='analyze':
        return obj({'request':string, **{k:string for k in DEEP}, 'refs':writing.array(string)})
    raise Invalid('不支持的阅读任务')


def directions(action):
    if action=='guide':
        return ('按每条来源的 id 逐条给出中文导读，不要把不同的新闻拼在一起。'
                'heading 是能读懂的中文标题，写谁做了什么，保留产品名与确切版本，尽量在 32 字内，最多 70 字。'
                'intro 用最多两句、100 字内的大白话说出实质变化和谁会关心，禁止官腔、空话和催促读者核查。'
                'translation 是原文标题和订阅摘要的忠实中文翻译，拆开长句，保留条件、单位和限定词，不超过 1800 字。'
                'check 只写资料中最关键的不确定之处，120 字以内，确实没有可留空。'
                '若只有标题或摘要残缺，明说资料有限，别补出不存在的功能、评价或日期。')
    return ('用自然的中文给编辑做一篇稍深入的解读。summary 说清发生了什么，impact 说对哪些人有何改变，'
            'example 用能从材料推出的简单例子解释，假设情境明确说是假设，limit 解释局限或还不知道什么。'
            '每段至多 280 个字，资料不足直接讲不足。refs 是确实使用的来源编号。不要给编辑代写个人判断。')


def chinese(value, limit, optional=False, line=False):
    value = writing.text(value, limit, optional=optional, line=line)
    if value and not re.search(r'[\u3400-\u9fff]', value):
        raise Invalid('本轮需要中文，请重试')
    return value


def current(db, job):
    data = json.loads(job['body'])
    if job['event'] and get_event(db,job['event'])['revision']!=job['revision']:
        raise Invalid('选题资料已变化')
    items = {}
    for rid, original in data['hashes'].items():
        item = lookup(db, rid)
        if not item or fingerprint(item)!=original:
            raise Invalid('原文有更新，本轮结果已作废')
        items[rid]=item
    return items


def finish(db, job, reply):
    items=current(db,job)
    action=job['action']
    writing.same_keys(reply, schema(action)['required'])
    if reply['request']!=job['nonce']:
        raise Invalid('AI 结果属于其他任务')
    if action=='guide':
        rows=reply['guides']
        if not isinstance(rows,list) or len(rows)!=len(items):
            raise Invalid('导读数量不一致，未覆盖已有内容')
        records=[]
        for r in rows:
            writing.same_keys(r, ('id',*FIELDS))
            item=items.pop(writing.validate_id(r['id'],items))
            records.append(dict(content_hash=item['content_hash'], url=item['url'],
                                heading=chinese(r['heading'],70,line=True), intro=chinese(r['intro'],160),
                                translation=chinese(r['translation'],1800), check=chinese(r['check'],160,optional=True),
                                origin='codex'))
        for note in records:
            put(db, 'lead:'+note['content_hash'], pack(note))
        stored = {'count':len(records)}
    else:
        refs=reply['refs']
        if not isinstance(refs,list) or not 1<=len(refs)<=len(items):
            raise Invalid('分析缺少来源')
        stored={k:chinese(reply[k],400) for k in DEEP}
        stored['refs']=list(dict.fromkeys(writing.validate_id(key,items) for key in refs))
    db.execute("UPDATE reading_requests SET state='done',finished=?,result=?,claim_hash=NULL,lease_until=NULL WHERE id=?",
               (now(),pack(stored),job['id']))
    audit(db, '完成'+READING[action], job['id'])


def latest(db, event):
    row = db.execute("""SELECT result FROM reading_requests WHERE action='analyze' AND state='done'
              AND event=? AND revision=? ORDER BY id DESC LIMIT 1""", (event['id'],event['revision'])).fetchone()
    return json.loads(row['result']) if row else None
