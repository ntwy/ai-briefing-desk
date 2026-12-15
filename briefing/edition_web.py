"""Multi-selection and editor review endpoints. The application-wide identity/CSRF gate applies."""
from datetime import datetime
import json

from flask import abort, current_app, flash, jsonify, redirect, render_template, request, send_file, url_for

from . import editor, edition, writing, reader, desk_ai
from .core import BJ, Invalid, tx


def render(db, i):
    iid = i['id']
    plan = edition.row(db, iid)
    doc = json.loads(plan['body'])
    refs = edition.sources(db, iid)
    topics = [dict(e, headline=edition.headline(db,e['id']),lead=editor.reading_note(db,e['id']),
                   verdict=reader.choice(db,e)['verdict'], shared=reader.choice(db,e)['share'])
              for e in editor.associated(db, iid)]
    active = edition.pending(db, iid)
    stale = bool(plan['step'] != 'pick' and plan['source_hash'] != edition.source_hash(db, iid))
    last = db.execute("SELECT * FROM edition_requests WHERE issue=? ORDER BY id DESC LIMIT 1", (iid,)).fetchone()
    preview = ''
    if active and active['channel'] == 'manual':
        preview = writing.task_prompt(edition.unpack_job(active))
    history = db.execute("""SELECT * FROM edition_history WHERE issue=? AND version<>? AND step<>'pick'
                            ORDER BY version DESC LIMIT 12""", (iid, i['version'])).fetchall()
    legacy=db.execute("""SELECT version,snapshot FROM issue_history WHERE issue=? AND
                         version<(SELECT min(version) FROM edition_history WHERE issue=?)
                         ORDER BY version DESC LIMIT 12""",(iid,iid)).fetchall()
    earlier = db.execute('SELECT * FROM issues WHERE id<>? ORDER BY id DESC LIMIT 12', (iid,)).fetchall()
    changed_copy=bool(doc.get('scenes') and writing.digest_for_caption(doc)!=doc.get('caption_basis'))
    return render_template('edition.html', changed_copy=changed_copy,active='draft', i=i, plan=plan, doc=doc, refs=refs,
                           topics=topics, pending=active, last=last, stale=stale, prompt=preview,
                           changed=history, earlier=earlier, legacy=legacy, actions=writing.ACTIONS, limit=writing.LIMIT,
                           local_now=datetime.now(BJ).strftime('%Y-%m-%dT%H:%M'),
                           demo_response=bool(current_app.config.get('EDITION_DEMO')),
                           station_allowed=current_app.config.get('EDITION_STATION', False))


def select(db, eid):
    f = request.form
    if f.get('select') not in ('yes', 'no'):
        raise Invalid('请选择加入或移出')
    info = edition.pick(db, eid, f['select']=='yes', f.get('day'))
    if request.headers.get('X-Brief-Interaction') == 'selection':
        return jsonify(**info,selected=[dict(id=key,title=edition.headline(db,key)) for key in info['ids']])
    flash(f"本期已选 {info['count']} 条，可继续选题或前往今日稿")
    return redirect(url_for('index'), code=303)


def register(app, db):
    @app.get('/edition/<int:iid>/export/<int:version>')
    def editorial_export(iid,version):
        c=db()
        with tx(c):
            final=edition.handoff(c,iid,version)
        response=jsonify(final)
        response.headers['Content-Disposition']=f'attachment; filename=editorial-{iid}-v{version}.json'
        return response

    @app.get('/edition/<int:iid>/export/<int:version>/image/<sha>')
    def editorial_image(iid,version,sha):
        c=db()
        with tx(c):
            proof=edition.handoff(c,iid,version)
            permitted={item['image']['sha'] for item in proof['export'] if item['image']}
            if sha not in permitted:
                abort(404)
            return send_file(edition.verified_file(sha),mimetype='image/png',conditional=False)

    @app.get('/edition/<int:iid>/state')
    def edition_state(iid):
        c = db()
        i = editor.issue(c, iid)
        task = edition.pending(c, iid)
        return jsonify(version=i['version'], job=task['id'] if task else None, active=bool(task), state=task['state'] if task else '')

    @app.get('/edition/<int:iid>/image/<image>')
    def edition_image(iid, image):
        c = db()
        editor.issue(c, iid)
        for source in edition.sources(c, iid).values():
            for photo in source['images']:
                if photo['id'] == image:
                    return send_file(edition.verified_file(photo['sha']), mimetype='image/png', conditional=False)
        abort(404)

    @app.post('/edition/<int:iid>/<action>')
    def edition_action(iid, action):
        c, f = db(), request.form
        version = f.get('version')
        notice = '已保存本次编辑'
        with tx(c):
            if action == 'convert':
                edition.convert(c, iid, version, f.get('confirm'))
                notice = '原稿已留在历史，选题已带入本期'
            elif action == 'back':
                if f.get('confirm') != 'yes':
                    raise Invalid('请确认要返回的步骤')
                edition.reset(c, iid, version, f.get('step'))
                notice = '已回到上一步，旧版可在历史中查看'
            elif action == 'move':
                edition.move(c,iid,version,f.get('event'),f.get('direction'))
                notice='已更新本期选题'
            elif action == 'scope':
                edition.save_scope(c, iid, version, f)
                notice = '已保存这一期要讲的要点'
            elif action == 'scenes':
                edition.save_scenes(c, iid, version, f)
                notice = '逐段意见和截图决定已保存，尚未开始制作'
            elif action == 'attach':
                if not request.files.get('png'):
                    raise Invalid('请选择一张原始 PNG 截图')
                sid = edition.attach(c, iid, version, f, request.files['png'].read())
                notice = f'已添加截图 P{sid}，请在对应镜头选择是否采用'
            elif action == 'request':
                kind = 'caption' if f.get('next')=='caption' and f.get('kind')=='revise' else f.get('kind')
                channel = f.get('channel')
                if channel == 'station' and not app.config.get('EDITION_STATION'):
                    raise Invalid('尚未授权工作站处理本轮内容')
                if channel == 'demo' and not app.config.get('EDITION_DEMO'):
                    raise Invalid('示例回答只可在演示库中使用')
                desk_ai.expire(c)
                if kind=='write':
                    edition.save_scope(c, iid, version, f)
                    version = editor.issue(c, iid)['version']
                elif kind in ('revise','caption'):
                    edition.save_scenes(c, iid, version, f)
                    version = editor.issue(c, iid)['version']
                jid = edition.open_task(c, iid, version, kind, channel)
                if kind=='explain' and f.get('next')=='write' and channel in ('demo','station'):
                    c.execute('UPDATE edition_requests SET auto_write=1 WHERE id=?',(jid,))
                if channel == 'demo':
                    for _ in range(2):
                        job=edition.pending(c,iid)
                        if not job:
                            break
                        task = edition.unpack_job(job)
                        reply = app.config['EDITION_DEMO'](task)
                        edition.complete(c, job['id'], reply, channel)
                    notice = '已展示虚构资料的示例结果，未调用在线 AI'
                elif channel == 'manual':
                    notice = '已整理本轮资料，请先检查，再交给你选择的 AI'
                else:
                    notice = '已提交给你的 Windows 工作站，本次不会制作视频'
            elif action == 'import':
                edition.mutable(c, iid, version)
                job = edition.pending(c, iid)
                if not job or str(job['id']) != f.get('job'):
                    raise Invalid('任务编号已变化，请刷新')
                edition.complete(c, job['id'], writing.read_json(f.get('response')), 'manual')
                notice = '本轮结果已通过格式与来源编号检查，请本人复核事实'
            elif action == 'cancel':
                edition.cancel(c, iid, version, f.get('job'))
                notice = '已取消接收本轮结果，原稿保留'
            elif action == 'prepare':
                if f.get('finish')!='yes':
                    raise Invalid('需要点击确认定稿')
                edition.save_scenes(c, iid, version, f)
                edition.prepare(c, iid, editor.issue(c, iid)['version'])
                notice = '已定稿，随时可以回到审稿。没有启动视频制作。'
            else:
                abort(404)
        if request.headers.get('X-Brief-Interaction')=='edition':
            return jsonify(message=notice, url=url_for('draft',iid=iid))
        flash(notice)
        return redirect(url_for('draft', iid=iid), code=303)
