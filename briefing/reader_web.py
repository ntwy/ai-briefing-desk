"""The event page can be read and used without checking, analysis or a note."""
from flask import abort, current_app, flash, jsonify, redirect, request, url_for

from . import reader, desk_ai, edition
from .core import Invalid, now, tx


def common(c):
    app=current_app
    active=reader.active(c)
    ai = bool(app.config.get('EDITION_STATION'))
    demo=bool(app.config.get('EDITION_DEMO'))
    return dict(desktop=ai, demo_local=demo, verdicts=reader.VERDICTS, online=desk_ai.online(c),
                ai_available=(ai or demo) and not reader.paused(c),
                ai_stopped=reader.paused(c),
                reading=active, reading_ids={r['id']:j for j in active for r in reader.unpack(j)['input']['sources']},
                ai_labels=reader.READING)


def event_view(db,e):
    last=db.execute("""SELECT id,action,state,error FROM reading_requests
                 WHERE event=? AND revision=? ORDER BY id DESC LIMIT 1""",(e['id'],e['revision'])).fetchone()
    return dict(decision=reader.choice(db,e), deep=reader.latest(db,e), last_read=last)


def index_view(c,rows):
    current=edition.selection(c)
    selected=[{'id':eid,'title':edition.headline(c,eid)} for eid in current['ids']]
    previous=c.execute('SELECT id,day,title FROM issues WHERE day<? ORDER BY day DESC LIMIT 1',(current['day'],)).fetchone()
    last=c.execute("SELECT * FROM reading_requests WHERE action='guide' AND event IS NULL ORDER BY id DESC LIMIT 1").fetchone()
    return dict(selected=selected,previous_issue=previous, last_read=last,
                choices={r['id']:reader.choice(c,r)['verdict'] for r in rows})


def register(app, db):
    @app.post('/reading/<int:eid>/<action>')
    def reading_action(eid,action):
        c=db()
        form=request.form
        ajax=request.headers.get('X-Brief-Interaction')=='reading'
        result={}
        target=url_for('event',eid=eid) if eid else url_for('index')
        with tx(c):
            if action in ('check','opinion'):
                result=reader.edit(c,eid,action,form)
                message=('已记录为「'+reader.VERDICTS[result['verdict']]+'」' if result['verdict'] else '已撤销标记') if action=='check' else (
                    '已保存，写稿时可参考' if result['share'] else '已保存，仅自己可见')
            elif action in ('guide','analyze'):
                if not (app.config.get('EDITION_STATION') or app.config.get('EDITION_DEMO')):
                    raise Invalid('请先启用 Windows 上的 Codex')
                desk_ai.expire(c)
                jid=reader.queue(c,action,ids=form.getlist('item'),eid=eid or None,refresh=bool(eid))
                message='已交给这台 Windows 上的 Codex'
                if app.config.get('EDITION_DEMO'):
                    job=c.execute('SELECT * FROM reading_requests WHERE id=?',(jid,)).fetchone()
                    reader.finish(c,job,app.config['EDITION_DEMO'](reader.unpack(job)))
                    message='已载入虚构示例，未调用在线 AI'
                result={'job':jid,'reload':True}
            elif action=='cancel':
                job=c.execute("SELECT id FROM reading_requests WHERE id=? AND state IN ('running','ready')",
                              (form.get('job'),)).fetchone()
                if not job:
                    raise Invalid('处理已结束，请刷新查看')
                c.execute("UPDATE reading_requests SET state='cancelled',finished=?,claim_hash=NULL WHERE id=?",
                          (now(),job['id']))
                result={'reload':True}
                message='已取消接收这次结果'
            else:
                abort(404)
        if ajax:
            return jsonify(message=message, **result)
        flash(message)
        return redirect(target,code=303)

    @app.get('/reading/<int:jid>/state')
    def reading_state(jid):
        job=db().execute('SELECT state FROM reading_requests WHERE id=?',(jid,)).fetchone()
        if not job:
            abort(404)
        return jsonify(state=job['state'],active=job['state'] in ('ready','running'))
