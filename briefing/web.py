from __future__ import annotations
import os, hmac, re, json, sqlite3, threading, time, glob
from datetime import datetime
from urllib.parse import urlsplit
from contextlib import closing
from flask import Flask,g,abort,request,render_template,redirect,url_for,send_file,flash,get_flashed_messages,jsonify,session
from .core import *
from .events import add_post,mark_change,get_event,visibility
from .safeurl import validate_feed
from . import editor,evidence,model,edition,edition_web,reader_web,desk_ai

def create_app(local=False,port=8767):
    app=Flask(__name__)
    hostname=f'127.0.0.1:{port}' if local else os.environ.get('BRIEF_HOST','').lower().rstrip('.')
    owner=os.environ.get('BRIEF_OWNER','').strip().casefold()
    if not local and (not re.fullmatch(r'[a-z0-9\-]+\.[a-z0-9.-]+\.ts\.net',hostname) or not owner or ',' in owner):
        raise Invalid('缺少专属 Tailscale 主机名或本人账号，拒绝启动')
    if local and (os.getenv('BRIEF_PRODUCTION')=='1' or os.getenv('INVOCATION_ID')):
        raise Invalid('服务端禁止启动无身份校验的预览模式')
    expected=('http' if local else 'https')+'://'+hostname
    with closing(connect()) as c:
        secret=setting(c,'csrf')
        bridge=os.getenv('BRIEF_CODEX_DESKTOP') if 'BRIEF_CODEX_DESKTOP' in os.environ else setting(c,'desktop_codex')
        if len(secret)<30:
            raise Invalid('请先运行 init')
    app.config.update(SECRET_KEY=digest('session-'+secret),MAX_CONTENT_LENGTH=11*1024*1024,MAX_FORM_PARTS=240,
                      SESSION_COOKIE_SECURE=not local,SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE='Strict',
                      SESSION_COOKIE_NAME='briefdesk' if local else '__Host-briefdesk')
    app.jinja_env.filters['bj']=bj
    app.jinja_env.filters['fromjson']=json.loads
    app.jinja_env.globals.update(cats=CATS,fields=FIELDS,today=today,local=local,range=range)
    app.json.ensure_ascii=False

    def db():
        if 'db' not in g:
            g.db=connect()
        return g.db

    app.config['EDITION_STATION']=not local and bridge=='1'
    edition_web.register(app, db)
    reader_web.register(app, db)
    desk_ai.register(app, db)

    def query(sql,*args):
        return db().execute(sql,args).fetchall()
    def one(sql,*args):
        return db().execute(sql,args).fetchone()
    def scalar(sql,*args):
        row=one(sql,*args)
        return row[0] if row is not None else 0
    def num(v):
        if not v or not re.fullmatch(r'[0-9]{1,12}',str(v)):
            raise Invalid('编号不正确')
        return int(v)
    def ok(msg,endpoint,**kw):
        flash(msg)
        return redirect(url_for(endpoint,**kw),code=303)

    @app.teardown_appcontext
    def close(exc):
        c=g.pop('db',None)
        if c is not None:
            c.close()

    @app.before_request
    def gate():
        if request.remote_addr!='127.0.0.1' or request.host.lower()!=hostname:
            abort(403)
        if not local:
            identity=request.headers.get('Tailscale-User-Login','').strip().casefold()
            if not identity or ',' in identity or not hmac.compare_digest(identity.encode(),owner.encode()):
                abort(403)
        if request.method not in ('GET','HEAD'):
            if request.headers.get('Origin') not in (None,expected) or request.headers.get('Sec-Fetch-Site','same-origin')!='same-origin':
                abort(403)
            token=request.headers.get('X-Brief-CSRF') or request.form.get('_csrf','')
            if not hmac.compare_digest(token.encode(),secret.encode()):
                abort(403)

    @app.after_request
    def protect(r):
        r.headers.update({'Cache-Control':'no-store, private','X-Frame-Options':'DENY','X-Content-Type-Options':'nosniff',
          # Native form navigation with no-referrer serializes Origin as "null".
          # Preserve Origin on internal POSTs, without sending a referrer off-site.
          'Referrer-Policy':'same-origin','Cross-Origin-Resource-Policy':'same-origin','Permissions-Policy':'camera=(), microphone=(), geolocation=()',
          'Content-Security-Policy':"default-src 'none'; style-src 'self'; script-src 'self'; font-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"})
        return r

    @app.errorhandler(403)
    def denied(_):
        return '拒绝访问',403,{'Content-Type':'text/plain; charset=utf-8'}

    @app.errorhandler(Invalid)
    def invalid(err):
        if request.path.startswith('/api/') or request.headers.get('X-Brief-Interaction') in ('reading','selection','edition'):
            return jsonify(error=str(err)),409
        return render_template('error.html',msg=str(err)),400

    @app.context_processor
    def shared():
        instant=datetime.now(BJ)
        return dict(csrf=secret, basket=edition.selection(db()), stamp=instant,shortdate=instant.strftime('%m 月 %d 日')+' · 星期'+'一二三四五六日'[instant.weekday()],
                    queued=scalar("SELECT count(*) FROM jobs WHERE state IN ('待领取','待审片','制作中')"),
                    paused=setting(db(),'paused')=='1',upcoming=slots(setting(db(),'clock',TIMES)),
                    latest_run=one('SELECT * FROM runs ORDER BY id DESC LIMIT 1'),**reader_web.common(db()))

    @app.get('/')
    def index():
        cat=request.args.get('cat','')
        q=request.args.get('q','').strip()[:100]
        scope=request.args.get('scope','all')
        sid=request.args.get('src','')
        when=request.args.get('when','')
        page=min(10000,max(1,request.args.get('page',1,type=int)))
        if cat and cat not in CATS:
            raise Invalid('未知资料分类')
        base=""" FROM events e JOIN items t ON t.event_id=e.id JOIN sources s ON t.source_id=s.id
                 LEFT JOIN settings z ON z.key='lead:'||t.content_hash AND t.withdrawn=0
                 AND json_extract(z.value,'$.url')=t.url WHERE """
        args=[]
        cond=["e.archived="+("1" if scope=="archive" else "0")]
        if scope=='saved':
            cond.append('e.star=1')
        if scope=='review':
            cond.append('e.needs_review=1')
        if scope not in ('archive','saved','review','muted'):
            cond.append('t.muted=0 AND s.muted=0 AND s.removed=0')
        if scope=='muted':
            cond.append('(t.muted=1 OR s.muted=1 OR s.removed=1)')
        if sid:
            cond.append('s.id=?');args.append(num(sid))
        if when in ('1','7','30'):
            start=(datetime.now(BJ).replace(hour=0,minute=0,second=0,microsecond=0)-timedelta(days=int(when)-1)).astimezone(UTC)
            cond.append('coalesce(t.published,t.modified,t.found)>=?');args.append(start.isoformat(timespec='seconds'))
        if q:
            cond.append("""instr(lower(e.title||' '||s.name||' '||t.title||' '||t.excerpt||' '||t.url||' '||e.fields||' '||e.personal||' '||coalesce(z.value,'')),lower(?))>0""");args.append(q)
        frag=base+' AND '.join(cond)
        counts={r[0]:r[1] for r in query('SELECT e.category,count(DISTINCT e.id)'+frag+' GROUP BY e.category',*args)}
        total=sum(counts.values())
        if cat:
            frag+=' AND e.category=?';args.append(cat)
        count=counts.get(cat,0) if cat else total
        pages=max(1,(count+14)//15)
        page=min(page,pages)
        # A single representative source per event, ordered by content date, not insertion order.
        rows=query("""WITH ranked AS (SELECT e.*,s.name AS source,s.id AS sid,s.priority,t.published,t.modified,t.found,t.url,t.excerpt,
                      t.id AS item_id,t.withdrawn,t.title AS original_title,z.value AS lead,coalesce(t.published,t.modified,t.found) AS sorttime,
                      row_number() OVER(PARTITION BY e.id ORDER BY t.withdrawn,s.priority DESC,t.id) AS n,
                      (SELECT count(*) FROM items WHERE event_id=e.id) AS evidence_count,
                      (SELECT count(*) FROM post_links WHERE event=e.id) AS post_count"""+frag+""")
                      SELECT * FROM ranked WHERE n=1 ORDER BY (published IS NULL AND modified IS NULL),
                      sorttime DESC,priority DESC,id DESC LIMIT 15 OFFSET ?""",*args,(page-1)*15)
        def browse(**kw):
            current=dict(cat=cat,q=q,scope=scope,src=sid,when=when)
            current.update(kw)
            return url_for('index',**{k:v for k,v in current.items() if v and v!='all'})
        return render_template('index.html',active='index',rows=rows,count=count,counts=counts,total=total,cat=cat,q=q,
            scope=scope,sid=sid,when=when,page=page,pages=pages,browse=browse,
            sources=query('SELECT * FROM sources WHERE removed=0 ORDER BY priority DESC,id'),
            issue=one('SELECT * FROM issues WHERE day=?',today()),
            active_sources=scalar('SELECT count(*) FROM sources WHERE enabled AND NOT removed'),
            ok_sources=scalar("SELECT count(*) FROM sources WHERE last_ok IS NOT NULL AND error='' AND enabled AND NOT removed"),
            fail_count=scalar("SELECT count(*) FROM sources WHERE last_state='失败' AND enabled AND NOT removed"),
            review_count=scalar('SELECT count(*) FROM events WHERE needs_review AND NOT archived'),**reader_web.index_view(db(),rows))

    @app.get('/event/<int:eid>')
    def event(eid):
        e=get_event(db(),eid)
        return render_template('event.html',active='index',e=e,**reader_web.event_view(db(),e),
          items=query("""SELECT i.*,s.name,s.note,z.value AS lead FROM items i JOIN sources s ON s.id=i.source_id
                     LEFT JOIN settings z ON z.key='lead:'||i.content_hash AND i.withdrawn=0 AND json_extract(z.value,'$.url')=i.url
                     WHERE i.event_id=? ORDER BY i.withdrawn,s.priority DESC,i.id""",eid),
          versions=query('SELECT v.* FROM item_versions v JOIN items i ON v.item_id=i.id WHERE i.event_id=? ORDER BY v.id DESC LIMIT 20',eid),
          posts=query('SELECT p.* FROM posts p JOIN post_links l ON l.post=p.id WHERE l.event=?',eid),
          analyses=query('SELECT * FROM analysis WHERE event=? ORDER BY id DESC LIMIT 5',eid),
          prev=query("SELECT * FROM event_versions WHERE event_id=? ORDER BY id DESC LIMIT 8",eid),
          ai_enabled=bool(model.cap() and setting(db(),'model_stop')!='1'))

    @app.post('/event/<int:eid>/<action>')
    def change(eid,action):
        f=request.form
        with tx(db()):
            e=get_event(db(),eid)
            if action in ('star','archive'):
                key={'star':'star','archive':'archived'}[action]
                newval=int(f.get('value')=='1')
                if key=='archived' and e['archived']!=newval:
                    for link in query("SELECT issue FROM issue_events WHERE event=?",eid):
                        editor.invalidate(db(),link['issue'],'资料归档状态有变化')
                db().execute(f"UPDATE events SET {key}=? WHERE id=?",(newval,eid))
                audit(db(),action,eid)
                if action=='star' and request.headers.get('X-Brief-Interaction')=='bookmark':
                    return jsonify(star=f.get('value')=='1')
            elif action=='topic':
                if f.get('batch')=='yes':
                    return edition_web.select(db(), eid)
                iid=editor.add_topic(db(),eid)
                return ok('已加入今日稿，可继续编辑','draft',iid=iid)
            elif action=='analyze':
                model.queue(db(),eid)
                return ok('已排入分析队列，费用开关单独控制','event',eid=eid)
            elif action=='edit':
                if str(e['revision'])!=f.get('revision'):
                    raise Invalid('资料已有更新，请刷新再编辑')
                cat=f.get('category')
                if cat not in CATS:
                    raise Invalid('请选择分类')
                field_data=json.loads(e['fields'])
                for k in FIELDS[e['category']]:
                    if 'f_'+k in f:
                        field_data[k]=f['f_'+k].strip()[:2000]
                personal=f.get('personal','').strip()[:3000]
                title=f.get('title','').strip()[:360]
                if not title:
                    raise Invalid('请输入选题标题')
                if (e['title'],e['fields'],e['personal'],e['category'])!=(title,pack(field_data),personal,cat):
                    mark_change(db(),eid,'事实或本人判断有改动')
                db().execute('UPDATE events SET title=?,category=?,fields=?,personal=?,needs_review=0 WHERE id=?',
                            (title,cat,pack(field_data),personal,eid))
                audit(db(),'复核资料',eid)
                return ok('已复核。修改内容后，关联稿件需重新确认','event',eid=eid)
            elif action=='merge':
                dest=num(f.get('dest'))
                d=get_event(db(),dest)
                if dest==eid or d['archived'] or e['archived']:
                    raise Invalid('请选择另一条未归档的目标选题')
                if one('SELECT * FROM issue_events WHERE event=?',eid):
                    raise Invalid('该选题已关联稿件，请先从稿件中移除')
                mark_change(db(),dest,'已合并同一事件的来源')
                mark_change(db(),eid,'来源合并到 '+str(dest))
                db().execute('UPDATE items SET event_id=? WHERE event_id=?',(dest,eid))
                db().execute('INSERT OR IGNORE INTO post_links SELECT post,? FROM post_links WHERE event=?',(dest,eid))
                db().execute("UPDATE events SET archived=1,event_key=?,personal=? WHERE id=?",(digest('merged:'+str(eid)),e['personal'],eid))
                db().execute("UPDATE events SET latest=(SELECT max(published) FROM items WHERE event_id=?),star=max(star,?) WHERE id=?",(dest,e['star'],dest))
                return ok('已保留多条来源，合并后请核对','event',eid=dest)
            else:
                raise Invalid('未知操作')
        return ok('已更新','event',eid=eid) if f.get('stay') else ok('已更新','index')

# Editorial, worker and evidence endpoints use the same gate as the source list.
    @app.get('/draft')
    @app.get('/draft/<int:iid>')
    def draft(iid=None):
        i=editor.issue(db(),iid) if iid else one('SELECT * FROM issues WHERE day=?',today())
        if i and i['stage']=='草稿' and edition.row(db(), i['id']):
            return edition_web.render(db(), i)
        topics=editor.associated(db(),i['id']) if i else []
        snapshot=editor.payload(db(),i['id']) if i else None
        if snapshot and 'storyboard' in snapshot:
            topics=[t for t in topics if t['id'] in {x['event'] for x in snapshot['topics']}]
        return render_template('draft.html',active='draft',i=i,
            topics=topics,notes={row['id']:editor.reading_note(db(),row['id']) for row in topics},
            citations={t['event']:t['sources'] for t in snapshot['topics']} if snapshot else {},
            proof=digest(pack(snapshot)) if snapshot else '',
            job=one('SELECT * FROM jobs WHERE issue=? AND version=?',i['id'],i['version']) if i else None,
            history=query('SELECT * FROM issue_history WHERE issue=? ORDER BY id DESC LIMIT 25',i['id']) if i else [],
            previous=query('SELECT * FROM issues ORDER BY day DESC LIMIT 20'))

    @app.post('/draft/<int:iid>/<action>')
    def edit_draft(iid,action):
        f=request.form
        v=f.get('version')
        with tx(db()):
            if iid and action in ('save','main','drop') and edition.row(db(),iid):
                raise Invalid('请在多选编排中修改本期稿件')
            if action=='save':
                editor.save(db(),iid,v,f)
            elif action=='approve' and f.get('confirm')=='yes':
                editor.approve(db(),iid,v,f.get('proof',''))
            elif action=='skip' and f.get('confirm')=='yes':
                editor.skip(db(),iid or None,v)
            elif action=='reopen':
                editor.reopen(db(),iid,v)
            elif action in ('main','drop'):
                editor.rearrange(db(),iid,v,num(f.get('event')),action)
            elif action in ('pass','return'):
                editor.review(db(),iid,v,action=='pass',f.get('note',''))
            else:
                raise Invalid('操作需要本人勾选确认')
        return ok('已记录本次决定，系统不会自动发布','draft',iid=iid or None)

    @app.get('/api/session')
    def api_session():
        return jsonify(csrf=secret,mode='local' if local else 'private')

    @app.post('/api/claim')
    def api_claim():
        d=request.get_json()
        if not isinstance(d,dict) or not isinstance(d.get('client'),str):
            raise Invalid('请提供客户端标识')
        with tx(db()):
            return jsonify(task=editor.claim(db(),d['client']))

    @app.post('/api/jobs/<int:jid>/check')
    def api_check(jid):
        d=request.get_json()
        if not isinstance(d,dict):
            raise Invalid('请提供本次任务凭证')
        with tx(db()):
            return jsonify(hash=editor.recheck(db(),jid,d.get('lease'))['approved_hash'])

    @app.post('/api/jobs/<int:jid>/finish')
    def api_finish(jid):
        d=request.get_json()
        if not isinstance(d,dict):
            raise Invalid('清单格式错误')
        with tx(db()):
            editor.finish(db(),jid,d.get('lease'),d.get('result'))
        return jsonify(ok=True)

    @app.get('/export/<int:iid>')
    def export(iid):
        i=editor.issue(db(),iid)
        if i['stage'] not in ('待领取','制作中','待审片','审片通过'):
            raise Invalid('未确认，不能导出制作包')
        j=one("SELECT payload FROM jobs WHERE issue=? AND version=? AND approved_hash=?",iid,i['version'],i['approved_hash'])
        if not j or digest(j['payload'])!=i['approved_hash'] or digest(pack(editor.payload(db(),iid)))!=i['approved_hash']:
            raise Invalid("版本校验失败")
        return j['payload'],200,{'Content-Type':'application/json','Content-Disposition':f'attachment; filename=issue-{iid}-v{i["version"]}.json'}

    @app.get('/posts')
    def posts():
        watched=[x.casefold() for x in setting(db(),'watch').split(',')]
        marks=','.join('?'*len(watched))
        chosen=request.args.get('filter','focus')
        cond=f'WHERE lower(p.author) IN ({marks})' if chosen=='focus' else "WHERE p.state='本人已核对'" if chosen=='checked' else ''
        rows=query(f"""SELECT p.*,(SELECT count(*) FROM shots WHERE post=p.id) AS images FROM posts p {cond}
                       ORDER BY p.found DESC,p.id DESC LIMIT 300""",*(watched if chosen=='focus' else []))
        return render_template('posts.html',active='posts',rows=rows,watch=setting(db(),'watch').split(','),chosen=chosen,
           stats=query('SELECT lower(author) AS handle,count(*) AS n,sum(state="本人已核对") AS checked FROM posts GROUP BY lower(author)'),
           total=scalar('SELECT count(*) FROM posts'),checked=scalar("SELECT count(*) FROM posts WHERE state='本人已核对'"))

    @app.get('/post/<int:pid>')
    @app.post('/post/<int:pid>/preview')
    def post(pid):
        p=one('SELECT * FROM posts WHERE id=?',pid)
        if not p:
            abort(404)
        peek=None
        if request.method=='POST':
            from .preview import preview
            try:
                with mutex('oembed'):
                    peek=preview(p['url'])
            except Exception:
                peek={'failed':True}
        return render_template('post.html',active='posts',p=p,peek=peek,
           shots=query('SELECT * FROM shots WHERE post=? ORDER BY id DESC',pid),
           linked=query('SELECT e.* FROM events e JOIN post_links l ON e.id=l.event WHERE l.post=?',pid))

    @app.post('/post/<int:pid>/<action>')
    def edit_post(pid,action):
        f=request.form
        with tx(db()):
            if action=='add':
                eid=num(f['event']) if f.get('event') else None
                if eid:
                    get_event(db(),eid)
                pid=add_post(db(),f.get('url'),'本人补录',eid)
                return ok('已保留链接，原帖待核实','post',pid=pid)
            if action=='watch':
                targets=list(dict.fromkeys(x.strip().lstrip('@') for x in re.split('[，,]',f.get('handles',''))))
                if len(targets)>30 or not all(re.fullmatch(r'[a-zA-Z0-9_]{1,15}',x) for x in targets):
                    raise Invalid('请用逗号分隔不超过 30 个有效账号')
                put(db(),'watch',','.join(targets))
                return ok('已更新关注列表','posts')
            if not one('SELECT * FROM posts WHERE id=?',pid):
                abort(404)
            if action=='upload':
                if not request.files.get('png'):
                    raise Invalid('请选择 PNG 原图')
                evidence.upload(db(),pid,request.files['png'].read(),f.get('captured'))
            elif action=='assess':
                evidence.assess(db(),pid,f)
            else:
                abort(404)
        return ok('已保存核验记录','post',pid=pid)

    @app.get('/shot/<int:sid>')
    def shot(sid):
        s=one('SELECT sha FROM shots WHERE id=?',sid)
        if not s or not re.fullmatch(r'[0-9a-f]{64}',s[0]):
            abort(404)
        p=data_dir()/'shots'/(s[0]+'.png')
        if not p.is_file() or p.is_symlink() or digest(p.read_bytes())!=s[0]:
            abort(404)
        return send_file(p,mimetype='image/png',conditional=False)

    @app.get('/sources')
    def sources():
        rows=query("""SELECT s.*,(SELECT max(modified) FROM items WHERE source_id=s.id AND withdrawn=0) latest_update
                   FROM sources s ORDER BY removed,enabled DESC,priority DESC,id""")
        return render_template('sources.html',active='sources',sources=rows,
           running=scalar("SELECT count(*) FROM service_requests WHERE type='collect' AND status='排队中'"),
           clock=setting(db(),'clock'),failed=sum(r['last_state']=='失败' and r['enabled'] and not r['removed'] for r in rows),
           enabled=sum(r['enabled'] and not r['removed'] for r in rows))

    @app.post('/source/<int:sid>/<action>')
    def source_edit(sid,action):
        f=request.form
        if action=='add':
            u=validate_feed(f.get('url',''))
            name=f.get('name','').strip()[:120]
            if not name:
                raise Invalid('请输入名称')
            with tx(db()):
                if one('SELECT id FROM sources WHERE url=?',u):
                    raise Invalid('地址已在库中，若已移除请先恢复')
                sid=db().execute("INSERT INTO sources(name,url,created) VALUES(?,?,?)",(name,u,now())).lastrowid
                audit(db(),'增加信源',sid)
            return ok('已添加，点击补采可立即读取','sources')
        with tx(db()):
            if action=='fetch':
                if setting(db(),'paused')=='1':
                    raise Invalid('采集已暂停，请先恢复')
                db().execute("INSERT OR IGNORE INTO service_requests(type,source_id,created) VALUES('collect',?,?)",(sid or None,now()))
                return ok('已排队。运行中的采集器会在下一次检查时读取','sources')
            s=one("SELECT * FROM sources WHERE id=?",sid)
            if not s:
                abort(404)
            if action=='toggle':
                db().execute('UPDATE sources SET enabled=1-enabled WHERE id=?',(sid,))
            elif action in ('remove','restore'):
                db().execute('UPDATE sources SET removed=?,enabled=? WHERE id=?',(int(action=='remove'),int(action!='remove'),sid))
            elif action=='update':
                prio=num(f.get('priority'))
                name=f.get('name','').strip()[:120]
                if not name or not 0<=prio<=100:
                    raise Invalid('请输入来源名和 0–100 的优先级')
                db().execute("""UPDATE sources SET name=?,priority=?,muted=?,include_words=?,exclude_words=? WHERE id=?""",
                          (name,prio,int(f.get('muted')=='1'),f.get('inc','').strip()[:300],f.get('exc','').strip()[:300],sid))
                s=one('SELECT * FROM sources WHERE id=?',sid)
                for item in query('SELECT * FROM items WHERE source_id=?',sid):
                    db().execute('UPDATE items SET muted=? WHERE id=?',(visibility(s,item['title'],item['excerpt']),item['id']))
            else:
                abort(404)
            audit(db(),action,sid)
        return ok('已保存信源设置，已有原文记录保留','sources')

    @app.get('/ops')
    def ops():
        runs=query('SELECT * FROM runs ORDER BY id DESC LIMIT 20')
        rid=request.args.get('run',runs[0]['id'] if runs else 0,type=int)
        logs=query('SELECT c.*,s.name FROM checks c JOIN sources s ON s.id=c.source_id WHERE run_id=? ORDER BY c.id',rid)
        return render_template('ops.html',active='ops',runs=runs,logs=logs,rid=rid,clock=setting(db(),'clock'),
            budget=model.cap(),spent=model.balance(db()),stopped=setting(db(),'model_stop')=='1',
            analyses=query('SELECT state,count(*) AS n FROM analysis GROUP BY state'),
            data_counts={label:scalar('SELECT count(*) FROM '+tab) for label,tab in [('来源','sources'),('原始资料','items'),('事件','events'),('X 原图','shots')]},
            backups=list_backups(),receipts=receipts(),audit=query('SELECT * FROM audit ORDER BY id DESC LIMIT 15'))

    @app.post('/settings/<action>')
    def configure(action):
        with tx(db()):
            if action=='clock':
                clock=request.form.get('clock','')
                slots(clock)
                put(db(),'clock',','.join(sorted(x.strip() for x in clock.replace('，',',').split(','))))
            elif action in ('pause','resume'):
                put(db(),'paused',int(action=='pause'))
            elif action in ('pause_desktop','resume_desktop') and app.config.get('EDITION_STATION'):
                put(db(),'desktop_paused',int(action=='pause_desktop'))
                if action=='pause_desktop':
                    desk_ai.stop_all(db())
            elif action=='stop_ai':
                put(db(),'model_stop',1)
                desk_ai.stop_all(db())
            else:
                abort(404)
            audit(db(),action,'运行设置')
        return ok('设置已更新','ops')

    def list_backups():
        directory=data_dir()/'outbox'
        return sorted([p.name for p in directory.glob('*.abk') if re.fullmatch(r'brief-[0-9]{8}T[0-9]{12}Z\.abk',p.name)
                      and p.is_file() and not p.is_symlink()],reverse=True)

    def receipts():
        return {r['key'][8:]:json.loads(r['value']) for r in query("SELECT key,value FROM settings WHERE key LIKE 'receipt:%'")}

    @app.get('/api/backups')
    def backup_list():
        return jsonify(files=list_backups(),receipts=receipts())

    @app.post('/api/backups/<name>/verified')
    def backup_verified(name):
        from .backups import hashfile
        body=request.get_json()
        if name not in list_backups():
            abort(404)
        if (not isinstance(body,dict) or body.get('integrity')!='ok' or not re.fullmatch('[0-9a-f]{64}',str(body.get('sha256','')))
            or body['sha256']!=hashfile(data_dir()/'outbox'/name)):
            raise Invalid('校验回执与服务器密文不一致')
        with tx(db()):
            key='receipt:'+name
            if not setting(db(),key):
                put(db(),key,pack(dict(sha256=body['sha256'],at=now())))
                audit(db(),'Windows 已恢复校验',name)
        return jsonify(ok=True)

    @app.get('/api/backups/<name>')
    def backup_read(name):
        if name not in list_backups():
            abort(404)
        return send_file(data_dir()/'outbox'/name,as_attachment=True,download_name=name)

    @app.get('/health')
    def health():
        return jsonify(ok=scalar('SELECT 1')==1,mode='local' if local else 'private',version=scalar('PRAGMA user_version'))
    return app

def local_loop():
    from .collector import collect,tick
    while True:
        try:
            with closing(connect()) as c:
                if setting(c,'paused')!='1':
                    row=c.execute("SELECT id,source_id FROM service_requests WHERE status='排队中' AND type='collect' ORDER BY id LIMIT 1").fetchone()
                    if row:
                        collect(c,source=row['source_id'],why='本机手动补采',log=False)
                        c.execute("UPDATE service_requests SET status='已完成',finished=? WHERE id=?",(now(),row['id']))
        except Exception as e:
            print('本机补采暂未执行',type(e).__name__,flush=True)
        time.sleep(5)

def serve_app(local,port):
    from waitress import serve
    app=create_app(local,port)
    if local:
        threading.Thread(target=local_loop,daemon=True).start()
    serve(app,host='127.0.0.1',port=port,threads=3,connection_limit=48,channel_timeout=45,
          max_request_body_size=11534336,expose_tracebacks=False,ident='briefdesk')
