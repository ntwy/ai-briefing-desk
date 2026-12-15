"""Editorial decisions for a daily issue. Call mutating functions inside core.tx()."""
import json
import os

from . import editor, evidence, writing, reader
from .core import (Invalid, audit, data_dir, digest, now, pack, re, secrets, today)


def row(db, iid):
    return db.execute('SELECT * FROM editions WHERE issue=?', (iid,)).fetchone()


def mutable(db, iid, version, steps=()):
    i = editor.issue(db, iid)
    editor.guard(i, version)
    if i['stage'] != '草稿':
        raise Invalid('本期已锁定，修改前需撤销制作确认或恢复草稿')
    plan = row(db, iid)
    if not plan or (steps and plan['step'] not in steps):
        raise Invalid('当前步骤已改变，请刷新查看本期进度')
    return i, plan, json.loads(plan['body'])


def pending(db, iid):
    return db.execute("""SELECT * FROM edition_requests WHERE issue=? AND state IN ('ready','running')
                         AND version=(SELECT version FROM issues WHERE id=?)""", (iid, iid)).fetchone()


def no_pending(db, iid):
    if pending(db, iid):
        raise Invalid('已有任务，请先等结果或取消本轮，再修改稿件')


def sources(db, iid):
    """Only public source text and asset numbers. Never read personal notes into AI requests."""
    result = {}
    for event in editor.associated(db, iid):
        eid = event['id']
        items = db.execute("""SELECT i.*,s.name FROM items i JOIN sources s ON s.id=i.source_id
             WHERE i.event_id=? AND NOT i.withdrawn ORDER BY s.priority DESC,i.id LIMIT 4""", (eid,)).fetchall()
        for item in items:
            ref = f"R{item['id']}"
            images = [dict(id='P' + str(im['id']), sha=im['sha'], credit=im['credit'])
                      for im in db.execute("""SELECT * FROM edition_images WHERE item=? AND fingerprint=?
                                              ORDER BY id DESC LIMIT 6""",
                                           (item['id'], digest(pack([item['content_hash'], item['url']]))))]
            result[ref] = dict(id=ref, event=eid, name=item['name'], title=item['title'], url=item['url'],
                               excerpt=item['excerpt'][:1100], published=item['published'], images=images)
        if not items:
            continue
        posts = db.execute("""SELECT p.*,s.id sid,s.sha FROM post_links l JOIN posts p ON p.id=l.post
            JOIN shots s ON s.post=p.id WHERE l.event=? AND p.state='本人已核对' AND s.state='本人已核对'
            ORDER BY p.id LIMIT 3""", (eid,)).fetchall()
        for p in posts:
            ref = f"X{eid}-{p['id']}"
            result[ref] = dict(id=ref, event=eid, name='X · @'+p['author'], title='经本人核对的原帖',
                               url=p['url'], excerpt=p['body'][:800], published=p['posted'],
                               images=[dict(id='X'+str(p['sid']), sha=p['sha'], credit='@'+p['author'])])
    return result


def source_hash(db, iid):
    rows = []
    for e in editor.associated(db, iid):
        c = reader.choice(db,e)
        rows.append((e['id'],e['revision'],e['archived'],c['verdict'] or 'confirmed',c['note_hash'] if c['share'] else ''))
    # Attaching a new, verified image doesn't change the text a reader approved.
    data = [{k: v for k,v in r.items() if k != 'images'} for r in sources(db, iid).values()]
    return digest(pack([rows, data]))


def check_sources(db, iid, plan):
    if not plan['source_hash'] or plan['source_hash'] != source_hash(db, iid):
        raise Invalid('选题或来源已更新，原稿仍可在历史记录查看。请重新合并解读。')


def path_for(sha):
    if not re.fullmatch(r'[a-f0-9]{64}', sha):
        raise Invalid('无效的截图摘要')
    folder = data_dir() / 'shots'
    if folder.is_symlink():
        raise Invalid('原图目录异常')
    return folder / (sha + '.png')


def verified_file(sha):
    file = path_for(sha)
    if (file.is_symlink() or not file.is_file() or file.stat().st_size > 10*1024*1024
            or digest(file.read_bytes()) != sha):
        raise Invalid('截图缺失或摘要不一致，请重新核对原图')
    return file


def attach(db, iid, version, form, image):
    _, plan, doc = mutable(db, iid, version, ('pick', 'read', 'review'))
    no_pending(db, iid)
    ref = form.get('ref', '')
    src = sources(db, iid).get(ref)
    if not src or not ref.startswith('R') or form.get('verified') != 'yes':
        raise Invalid('请核对入选原文、截图内容、使用范围和隐私后勾选')
    item = db.execute('SELECT * FROM items WHERE id=? AND withdrawn=0', (int(ref[1:]),)).fetchone()
    fingerprint = digest(pack([item['content_hash'], item['url']]))
    credit = writing.text(form.get('credit', ''), 90, line=True)
    captured = evidence.parse_bj(form.get('captured', ''))
    evidence.read_png(image)
    sha = digest(image)
    if db.execute('SELECT 1 FROM edition_images WHERE sha=?', (sha,)).fetchone() or \
            db.execute('SELECT 1 FROM shots WHERE sha=?', (sha,)).fetchone():
        raise Invalid('原图已登记，不能重复或跨来源冒用同一张图')
    existing = db.execute('SELECT count(*) FROM edition_images WHERE item=? AND fingerprint=?',
                          (item['id'], fingerprint)).fetchone()[0]
    if existing >= 6:
        raise Invalid('此来源已有六张原图，请从已核对的图片中选择')
    path = path_for(sha)
    path.parent.mkdir(exist_ok=True, mode=0o700)
    if not path.exists():
        tmp = path.parent / (secrets.token_hex(12) + '.partial')
        with tmp.open('xb') as f:
            f.write(image)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(path)
    verified_file(sha)
    sid = db.execute("""INSERT INTO edition_images(item,fingerprint,sha,captured,added,credit)
              VALUES (?,?,?,?,?,?)""", (item['id'], fingerprint, sha, captured, now(), credit)).lastrowid
    store(db, iid, plan['step'], doc, '核对并添加截图 P' + str(sid), plan['source_hash'])
    return sid


def record(db, iid, reason):
    item = row(db, iid)
    if not item:
        return
    i = editor.issue(db, iid)
    db.execute("""INSERT INTO edition_history(issue,version,step,reason,at,body,source_hash)
         VALUES(?,?,?,?,?,?,?)""", (iid, i['version'], item['step'], reason, now(), item['body'], item['source_hash']))
    db.execute("""UPDATE edition_requests SET state='outdated',finished=? WHERE issue=? AND version<>?
                  AND state IN ('ready','running')""", (now(), iid, i['version']))


def store(db, iid, step, doc, why, fingerprint):
    db.execute('UPDATE editions SET step=?,body=?,updated=?,source_hash=? WHERE issue=?',
               (step, pack(doc), now(), fingerprint, iid))
    editor.invalidate(db, iid, why)


def selection(db):
    issue = db.execute('SELECT * FROM issues WHERE day=?', (today(),)).fetchone()
    events = editor.associated(db, issue['id']) if issue else []
    return {'ids': [e['id'] for e in events], 'count': len(events), 'limit': writing.LIMIT,
            'iid': issue['id'] if issue else 0, 'day': today(), 'version': issue['version'] if issue else 0,
            'manual': bool(issue and not row(db, issue['id'])),
            'locked': bool(issue and issue['stage'] != '草稿')}


def headline(db,eid):
    note=editor.reading_note(db,eid)
    return note['heading'] if note else db.execute('SELECT title FROM events WHERE id=?',(eid,)).fetchone()[0]


def move(db,iid,version,eid,direction):
    _,plan,doc=mutable(db,iid,version,('pick',))
    no_pending(db,iid)
    ids=[e['id'] for e in editor.associated(db,iid)]
    if str(eid) not in {str(k) for k in ids} or direction not in ('up','down','remove'):
        raise Invalid('这条选题不在当前稿件中')
    n=ids.index(int(eid))
    if direction=='remove':
        ids.pop(n)
    else:
        other=n+(-1 if direction=='up' else 1)
        if not 0<=other<len(ids):
            raise Invalid('已经到达边界')
        ids[n],ids[other]=ids[other],ids[n]
    db.execute('DELETE FROM issue_events WHERE issue=?',(iid,))
    db.executemany('INSERT INTO issue_events(issue,event,pos) VALUES (?,?,?)',
                   [(iid,key,index) for index,key in enumerate(ids)])
    title=headline(db,ids[0]) if ids else '待选题'
    db.execute('UPDATE issues SET title=? WHERE id=?',(title[:140],iid))
    store(db,iid,'pick',{},'移出选题' if direction=='remove' else '调整选题顺序','')


def create(db, iid):
    db.execute("INSERT INTO editions(issue,step,updated) VALUES(?,'pick',?)", (iid, now()))


def convert(db, iid, version, consent):
    i = editor.issue(db, iid)
    editor.guard(i, version)
    if consent != 'yes' or i['stage'] != '草稿' or row(db, iid):
        raise Invalid('请先确认将原稿保存在版本记录，再开始新一轮编辑')
    create(db, iid)
    db.execute("UPDATE issues SET script='',viewpoint='',caption='' WHERE id=?", (iid,))
    editor.invalidate(db, iid, '原手写稿已保存在历史，转为多选编排')


def pick(db, eid, selected, day):
    if day != today():
        raise Invalid('已跨过北京时间零点，请刷新后为新的一天选题')
    item = db.execute('SELECT * FROM events WHERE id=?', (eid,)).fetchone()
    if not item or selected and item['archived']:
        raise Invalid('请先选择有效且未归档的选题')
    if selected and reader.choice(db,item)['verdict']=='wrong':
        raise Invalid('已标记错误，不能加入。若是误点，可以在选题详情再次点击「错误」撤销。')
    info = selection(db)
    if info['locked']:
        raise Invalid('本期已经确认或跳过，请先回到今日稿恢复成草稿')
    if info['manual']:
        old = editor.issue(db, info['iid'])
        if any(old[k] for k in ('script','viewpoint','caption')):
            raise Invalid('已有手写稿。先打开「今日稿」选择是否转入多选编排，原稿会保留在历史。')
        create(db, info['iid'])
        editor.invalidate(db, info['iid'], '从空白手写稿继续选题')
        info = selection(db)
    if selected == (eid in info['ids']):
        return info
    if selected and info['count'] >= writing.LIMIT:
        raise Invalid(f'本期最多预选 {writing.LIMIT} 条，请先移出一条')
    iid = info['iid']
    if not iid:
        iid = editor.add_topic(db, eid)
        create(db, iid)
        record(db, iid, '选入本期')
    else:
        no_pending(db, iid)
        plan = row(db, iid)
        if plan['step'] != 'pick':
            raise Invalid('本期已有解读或脚本。请先在今日稿点击「重新选题」，上版会保留。')
        ids = info['ids']
        if selected:
            ids.append(eid)
        else:
            ids.remove(eid)
        db.execute('DELETE FROM issue_events WHERE issue=?', (iid,))
        db.executemany('INSERT INTO issue_events(issue,event,pos) VALUES(?,?,?)',
                       [(iid, key, index) for index, key in enumerate(ids)])
        title = headline(db,ids[0]) if ids else '待选题'
        db.execute('UPDATE issues SET title=? WHERE id=?', (title[:140], iid))
        store(db, iid, 'pick', {}, '选入本期' if selected else '移出本期', '')
    return selection(db)


def reset(db, iid, version, target):
    _, plan, doc = mutable(db, iid, version)
    no_pending(db, iid)
    if target == 'pick':
        doc = {}
        db.execute("UPDATE issues SET script='',viewpoint='',caption='' WHERE id=?", (iid,))
        store(db, iid, 'pick', doc, '重新选题，已保留上版', '')
        return
    check_sources(db, iid, plan)
    if target == 'read' and plan['step'] in ('proof', 'review'):
        doc = {k:doc[k] for k in ('summary','blocks')}
        db.execute("UPDATE issues SET script='',viewpoint='',caption='' WHERE id=?", (iid,))
    elif target == 'review' and plan['step'] == 'proof':
        doc.pop('export', None)
    else:
        raise Invalid('暂时无法回到该步骤')
    store(db, iid, target, doc, '返回上一步，保留上一版', plan['source_hash'])


def save_scope(db, iid, version, form):
    _, plan, doc = mutable(db, iid, version, ('read',))
    no_pending(db, iid)
    check_sources(db, iid, plan)
    for b in doc['blocks']:
        key = b['id']
        b['include'] = form.get('include_' + key) == 'yes'
    store(db, iid, 'read', doc, '调整本期要讲的内容', plan['source_hash'])


def save_scenes(db, iid, version, form):
    _, plan, doc = mutable(db, iid, version, ('review',))
    no_pending(db, iid)
    check_sources(db, iid, plan)
    refs = sources(db, iid)
    doc['title'] = writing.text(form.get('title'), 140, line=True)
    caption = writing.text(form.get('caption'), 600)
    edited_caption = caption != doc['caption']
    doc['caption'] = caption
    for s in doc['scenes']:
        key = s['id']
        decision = form.get('decision_' + key)
        if decision not in ('pending', 'keep', 'revise', 'drop'):
            raise Invalid('每段请选择保留、修改或删除')
        s['decision'] = decision
        if decision == 'drop':
            s['feedback'] = ''
            continue
        s.update(writing.line_fields({name:form.get(name+'_'+key) for name in ('heading','voice','visual')}))
        s['feedback'] = writing.text(form.get('feedback_' + key, ''), 500, optional=True)
        choice = form.get('evidence_' + key)
        options = {p['id'] for p in refs[s['ref']]['images']}
        if choice in options:
            s['image'], s['evidence'] = choice, 'use'
        elif choice in ('omit', 'pending', 'need'):
            s['evidence'] = choice
            if choice == 'omit':
                s['image'] = ''
        else:
            raise Invalid('此截图与口播引用的原文不匹配，请重新选择')
    if edited_caption:
        doc['caption_basis']=writing.digest_for_caption(doc)
    db.execute('UPDATE issues SET title=? WHERE id=?', (doc['title'], iid))
    store(db, iid, 'review', doc, '逐镜审稿，保存取舍与修改意见', plan['source_hash'])


def build_input(action, refs, doc, events, db):
    if action=='caption':
        scenes=[{'voice':s['voice']} for s in doc['scenes'] if s['decision']!='drop']
        if not scenes:
            raise Invalid('请至少保留一段口播，再更新配文')
        return {'scenes':scenes}
    selected = set(refs)
    payload = {}
    if action in ('write','revise'):
        blocks = []
        for b in doc['blocks']:
            if not b['include']:
                continue
            fields = {k:b[k] for k in ('id','heading','facts','why','caution','refs')}
            event=next(e for e in events if e['id']==refs[b['refs'][0]]['event'])
            if reader.choice(db,event)['share'] and event['personal']:
                fields['intuition']=event['personal']
            blocks.append(fields)
        if not blocks:
            raise Invalid('请保留至少一个要点再写稿')
        if action == 'revise':
            targets = []
            for s in doc['scenes']:
                if s['decision'] == 'revise':
                    if not s['feedback']:
                        raise Invalid('请在要重写的段落下写明修改意见')
                    targets.append({k:s[k] for k in ('id','block','ref','heading','voice','visual','feedback')})
                elif s['decision'] == 'pending' and s['feedback']:
                    raise Invalid('有修改意见的段落，请选「让 AI 改」或清空意见')
            if not targets:
                raise Invalid('选择「让 AI 改」并写出要修改的地方')
            payload['targets'] = targets
            blocks = [b for b in blocks if b['id'] in {s['block'] for s in targets}]
        selected = {ref for b in blocks for ref in b['refs']}
        payload['blocks'] = blocks
    # Exclude private comments, raw files, SHA digests, titles written by the editor,
    # unselected sources and all prior versions from the external text exchange.
    payload['sources'] = [
        {k:v for k,v in ref.items() if k not in ('images','url')} |
        {'images':[{'id':p['id']} for p in ref['images']]}
        for key, ref in refs.items() if key in selected]
    for r in payload['sources']:
        event=next(e for e in events if e['id']==r['event'])
        verdict=reader.choice(db,event)['verdict']
        if verdict=='wrong':
            raise Invalid('有已标错的素材，请移出后再继续')
        if verdict=='unclear':
            r['verification']='本人无法核对，只能标明出处并保留疑问'
    if len(pack(payload).encode('utf8')) > 175000:
        raise Invalid('所选资料过多，请精简后再试')
    return payload


def open_task(db, iid, version, action, channel):
    step = {'explain':'pick', 'write':'read', 'revise':'review','caption':'review'}.get(action)
    if not step or channel not in ('manual', 'demo', 'station'):
        raise Invalid('不支持的编排请求')
    _, plan, doc = mutable(db, iid, version, (step,))
    no_pending(db, iid)
    refs = sources(db, iid)
    events = editor.associated(db, iid)
    if not events or len(events) > writing.LIMIT:
        raise Invalid('请先在选题台勾选本期要用的资料')
    if any(e['archived'] or e['id'] not in {v['event'] for v in refs.values()} for e in events):
        raise Invalid('有选题已被归档或没有可用来源，请检查后再试')
    if action != 'explain':
        check_sources(db, iid, plan)
    if channel == 'station' and reader.paused(db):
        raise Invalid('模型任务已被停用')
    db.execute("""UPDATE edition_requests SET state='outdated',finished=? WHERE issue=? AND version<>?
                  AND state IN ('ready','running')""", (now(), iid, version))
    data = build_input(action, refs, doc, events, db)
    job = db.execute("""INSERT INTO edition_requests(issue,version,action,source_hash,channel,nonce,body,state,created)
        VALUES(?,?,?,?,?,?,?,'ready',?)""", (iid, version, action, source_hash(db, iid), channel,
                                            secrets.token_hex(12), pack(data), now())).lastrowid
    audit(db, '申请' + writing.ACTIONS[action], iid, channel)
    return job


def unpack_job(job):
    return dict(id=job['id'], action=job['action'], nonce=job['nonce'], input=json.loads(job['body']))


def complete(db, jid, result, channel, lease=''):
    job = db.execute('SELECT * FROM edition_requests WHERE id=?', (jid,)).fetchone()
    if not job or job['channel'] != channel or job['state'] != ('running' if channel=='station' else 'ready'):
        raise Invalid('任务已结束或已失效，未改动原稿')
    if channel == 'station' and (not job['claim_hash'] or not secrets.compare_digest(job['claim_hash'], digest(lease))
                                  or reader.paused(db)):
        raise Invalid('工作站凭据已失效或分析已暂停')
    iid = job['issue']
    _, plan, doc = mutable(db, iid, job['version'])
    if source_hash(db,iid) != job['source_hash']:
        raise Invalid('来源已变动，不能使用旧结果')
    doc = writing.accept(unpack_job(job), result, doc)
    db.execute("UPDATE edition_requests SET state='done',finished=?,claim_hash=NULL WHERE id=?", (now(), jid))
    step = 'read' if job['action']=='explain' else 'review'
    if step=='review':
        db.execute("UPDATE issues SET title=? WHERE id=?", (doc['title'], iid))
    store(db, iid, step, doc, writing.ACTIONS[job['action']]+'完成', job['source_hash'])
    if job['action']=='explain' and job['auto_write'] and channel in ('station','demo'):
        open_task(db,iid,editor.issue(db,iid)['version'],'write',channel)


def cancel(db, iid, version, jid):
    mutable(db, iid, version)
    job = pending(db, iid)
    if not job or str(job['id']) != str(jid):
        raise Invalid('本轮已经结束')
    db.execute("UPDATE edition_requests SET state='cancelled',finished=?,claim_hash=NULL WHERE id=?", (now(), jid))
    audit(db, '取消本轮编辑', iid)


def prepare(db, iid, version):
    i, plan, doc = mutable(db, iid, version, ('review',))
    no_pending(db, iid)
    check_sources(db, iid, plan)
    refs = sources(db, iid)
    kept = [s for s in doc['scenes'] if s['decision'] != 'drop']
    if not kept or any(s['decision'] != 'keep' for s in kept):
        raise Invalid('每段请明确选择保留或删除，至少保留一段')
    if any(s['feedback'] for s in kept):
        raise Invalid('还有未处理的修改意见。请先改稿，或清空已解决的意见')
    if any(s['evidence'] not in ('use','omit') for s in kept):
        raise Invalid('请为每个保留段落确定截图，缺图时可明确选择不用截图')
    export = []
    for scene in kept:
        src = refs[scene['ref']]
        if reader.choice(db,reader.get_event(db,src['event']))['verdict']=='wrong':
            raise Invalid('该条原文已标记错误，请返回选题移除')
        pic = None
        if scene['evidence'] == 'use':
            image = next((p for p in src['images'] if p['id']==scene['image']), None)
            if not image:
                raise Invalid('截图已失效，请重新核对')
            verified_file(image['sha'])
            pic = {'sha':image['sha'], 'credit':image['credit']}
        export.append(dict(heading=scene['heading'], voice=scene['voice'], visual=scene['visual'],
                           event=src['event'], url=src['url'], image=pic))
    script = writing.text('\n'.join(s['voice'] for s in export), 3000)
    doc['export'] = export
    db.execute("UPDATE issues SET title=?,script=?,viewpoint='',caption=? WHERE id=?",
               (doc['title'], script, doc['caption'], iid))
    store(db, iid, 'proof', doc, '本人定稿，未发起制作', plan['source_hash'])


def project(db, data):
    """Add only accepted scenes and their citations to the final production envelope."""
    plan = row(db, data['id'])
    if not plan or plan['step'] != 'proof':
        return data
    scenes = json.loads(plan['body'])['export']
    for t in data['topics']:
        links = {s['url'] for s in scenes if s['event']==t['event']}
        if links:
            t['sources'] = [s for s in t['sources'] if s['url'] in links]
        else:
            t['sources'] = []
    data['topics'] = [t for t in data['topics'] if t['sources']]
    data['storyboard'] = scenes
    return data


def check_proof(db, iid):
    plan = row(db, iid)
    if not plan:
        return
    if plan['step'] != 'proof':
        raise Invalid('请先逐段审阅并核对最终稿，尚不能制作')
    check_sources(db, iid, plan)
    export = json.loads(plan['body'])['export']
    if not export or '\n'.join(s['voice'] for s in export) != editor.issue(db, iid)['script']:
        raise Invalid('分镜与口播已改变，请重新核对')
    for scene in export:
        if scene['image']:
            verified_file(scene['image']['sha'])


SCHEMA='ai-briefing-desk.editorial.v1'


def handoff(db, iid, version):
    """A current editorial proof is a read-only input, never an approval to produce."""
    i,_,doc=mutable(db, iid, version, ('proof',))
    check_proof(db, iid)
    exported=dict(schema=SCHEMA,issue=iid,version=i['version'],day=i['day'],
                  title=doc['title'],caption=doc['caption'],export=doc['export'])
    exported['fingerprint']=digest(pack(exported))
    return exported
