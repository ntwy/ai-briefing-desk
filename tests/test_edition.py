"""Offline contract tests for the private desktop bridge and the editorial UI."""
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image,ImageDraw

from briefing import backups, desk_ai, edition, editor, reader, writing
from briefing.core import ROOT, Invalid, connect, data_dir, digest, init, now, pack, setting, today, tx
from briefing.events import get_event, mark_change, store_item
from briefing.web import create_app
from demo import seed
from demo_replies import simulate
from studio import copydesk


class Edition(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        context=patch.dict(os.environ,BRIEF_DATA=str(self.root/'data'),BRIEF_PRODUCTION='0',
                          BRIEF_HOST='desk.example.ts.net',BRIEF_OWNER='writer@example.org',
                          BRIEF_CODEX_DESKTOP='1',BRIEF_ALLOW_API='off')
        context.start()
        self.addCleanup(context.stop)
        seed()
        self.db=connect()
        self.addCleanup(self.db.close)
        self.app=create_app()
        self.app.testing=True
        self.web=self.app.test_client()
        self.origin='https://desk.example.ts.net'
        self.h={'Origin':self.origin, 'Tailscale-User-Login':'writer@example.org',
                'X-Brief-CSRF':setting(self.db,'csrf'),'Sec-Fetch-Site':'same-origin'}

    def get(self,path):
        return self.web.get(path,base_url=self.origin,headers=self.h)

    def send(self,path,expected=303,kind='',**data):
        h=dict(self.h)
        if kind:
            h['X-Brief-Interaction']=kind
        r=self.web.post(path,base_url=self.origin,headers=h,data=data)
        self.assertEqual(r.status_code,expected,(path,r.text[:100]))
        return r

    def api(self,path,body):
        r=self.web.post('/api/desk/'+path,base_url=self.origin,headers=self.h,json=body)
        self.assertEqual(r.status_code,200,r.text[:200])
        return r.json

    def pick(self,eid,yes=True,code=200):
        return self.send(f'/event/{eid}/topic',code,'selection',batch='yes',select='yes' if yes else 'no',day=today()).json

    def act(self,path,expected=303,**data):
        data.setdefault('version',self.ver())
        h=self.h
        r=self.web.post('/edition/1/'+path,base_url=self.origin,headers=h,data=data)
        self.assertEqual(r.status_code,expected,(path,r.text.split('操作未完成</h2>')[-1][:150]))
        return r

    def ver(self):
        return editor.issue(self.db,1)['version']

    def doc(self):
        return json.loads(edition.row(self.db,1)['body'])

    def task(self):
        j=self.api('next',{})['task']
        tag={'family':j['family'],'lease':j['lease'],'id':j['task']['id']}
        self.assertTrue(self.api('check',tag)['active'])
        prompt,schema=copydesk.prepare(j['task'])
        self.assertIn(j['task']['nonce'],prompt)
        self.assertEqual(schema['properties']['request']['enum'],[j['task']['nonce']])
        return j['task'],tag

    def complete(self,task,tag,expected=True):
        r=self.api('finish',dict(tag,result=simulate(task)))
        self.assertEqual(r['accepted'],expected)
        self.assertFalse(self.api('check',tag)['active'])

    def edit(self,eid,note,share='no'):
        item=get_event(self.db,eid)
        self.send(f'/reading/{eid}/opinion',revision=item['revision'],personal=note,share=share,
                  note_hash=reader.choice(self.db,item)['note_hash'])

    def ask(self,what,**extra):
        return self.act('request',kind=what,channel='station',**extra)

    def begin(self):
        for n in (1,2,3,4):
            self.pick(n)
        self.ask('explain',next='write')
        self.complete(*self.task())
        self.complete(*self.task())
        self.assertEqual(edition.row(self.db,1)['step'],'review')

    def fields(self):
        doc=self.doc()
        f={k:doc[k] for k in ('title','caption')}
        for s in doc['scenes']:
            key=s['id']
            for k in ('heading','voice','visual'):
                f[k+'_'+key]=s[k]
            f['decision_'+key]='keep' if s['decision']=='pending' else s['decision']
            f['evidence_'+key]='omit'
        return f

    def test_private_gate_all_paths_and_local_bridge_opt_in(self):
        for path in ('/reading/1/state','/edition/1/state','/edition/1/image/P1','/static/edition.css'):
            self.assertEqual(self.web.get(path,base_url=self.origin).status_code,403)
        for name in ('next','finish','presence','check'):
            for h in ({},dict(self.h,Origin='null'),dict(self.h,Origin='https://other.invalid'),
                      dict(self.h,**{'X-Brief-CSRF':'bad'})):
                r=self.web.post('/api/desk/'+name,headers=h,base_url=self.origin,json={})
                self.assertEqual(r.status_code,403)
        self.app.config['EDITION_STATION']=False
        self.assertEqual(self.web.post('/api/desk/next',headers=self.h,base_url=self.origin,json={}).status_code,404)
        self.send('/reading/1/analyze',400)
        self.pick(1)
        self.ask('explain',expected=400)
        self.act('request',expected=400,kind='explain',channel='demo')

    def test_progressive_multiselect_duplicates_and_midnight(self):
        for n in (3,2,1,4):
            info=self.pick(n)
            self.assertEqual(len(info['selected']),info['count'])
        self.assertEqual(info['ids'],[3,2,1,4])
        v=self.ver()
        self.assertEqual(self.pick(3)['version'],v)
        self.act('move',direction='up',event=2)
        self.assertEqual(edition.selection(self.db)['ids'],[2,3,1,4])
        self.act('move',expected=400,version=v,event=2,direction='remove')
        self.assertEqual(self.pick(4,False)['ids'],[2,3,1])
        self.send('/event/4/topic',400,batch='yes',select='yes',day='2001-01-01')
        self.assertIn('合并分析并写稿',self.get('/draft').text)
        self.assertEqual(self.get('/draft').headers.get('Referrer-Policy'),'same-origin')
        self.assertEqual(self.get('/event/2').status_code,200)
        self.assertEqual(self.get('/ops').status_code,200)
        self.assertEqual(self.get('/').status_code,200)

    def test_choice_states_skip_wrong_and_source_change(self):
        self.send('/reading/1/check',revision=99,previous='',verdict='wrong',expected=400)
        self.send('/reading/1/check',revision=2,previous='wrong',verdict='unclear',expected=400)
        e=get_event(self.db,2)
        self.assertFalse(reader.choice(self.db,e)['verdict'])
        self.send('/reading/2/check',revision=e['revision'],previous='',verdict='wrong')
        self.pick(2,code=409)
        self.send('/reading/2/check',revision=e['revision'],previous='wrong',verdict='wrong')
        self.pick(2)
        self.send('/reading/2/check',revision=e['revision'],previous='',verdict='unclear')
        self.ask('explain')
        task,tag=self.task()
        self.assertIn('无法核对',pack(task))
        with tx(self.db):
            mark_change(self.db,2,'fixture update')
        self.assertEqual(reader.choice(self.db,get_event(self.db,2))['verdict'],'')
        self.complete(task,tag,False)
        self.assertEqual(edition.row(self.db,1)['step'],'pick')

    def test_privacy_share_only_during_writing(self):
        self.edit(1,'private-by-default')
        self.edit(2,'共享给写稿阶段的评论','yes')
        self.send('/reading/1/analyze')
        task,tag=self.task()
        self.assertNotIn('private-by-default',pack(task))
        self.complete(task,tag)
        self.assertIn('还不知道什么',self.get('/event/1').text)
        self.pick(1);self.pick(2)
        self.ask('explain',next='write')
        task,tag=self.task()
        self.assertNotIn('private-by-default',pack(task))
        self.assertNotIn('共享给写稿',pack(task))
        self.assertFalse(self.api('finish',dict(tag,result=simulate(task),lease='z'*43))['accepted'])
        self.complete(task,tag)
        task,tag=self.task()
        self.assertNotIn('private-by-default',pack(task))
        self.assertNotIn('https://',pack(task))
        self.assertIn('共享给写稿',pack(task))
        self.complete(task,tag)
        self.assertNotIn('private-by-default',pack(self.doc()))
        self.assertNotIn('private-by-default',self.get('/draft').text)
        self.assertIn('共享给写稿',self.doc()['scenes'][1]['voice'])
        self.edit(1,'另一个仅自己可见的笔记')
        self.assertIn('连读口播',self.get('/draft').text)

    def test_one_click_to_review_selective_revision_and_no_video(self):
        self.begin()
        self.assertEqual(len(self.doc()['blocks']),4)
        f=self.fields()
        original=self.doc()
        f.update(decision_S2='revise',decision_S4='drop',feedback_S2='短一点')
        self.ask('revise',**f)
        task,tag=self.task()
        self.assertEqual([s['id'] for s in task['input']['targets']],['S2'])
        self.assertNotIn(original['scenes'][0]['voice'],pack(task))
        self.assertEqual(len(task['input']['blocks']),1)
        self.complete(task,tag)
        self.assertEqual(self.doc()['scenes'][0]['voice'],original['scenes'][0]['voice'])
        self.assertEqual(self.doc()['scenes'][1]['previous'],original['scenes'][1]['voice'])
        self.assertEqual(self.doc()['scenes'][3]['decision'],'drop')
        self.assertIn('上一版口播',self.get('/draft').text)
        f=self.fields()
        f.update(decision_S2='revise',feedback_S2='改成：这个样本只有一分钟。')
        self.ask('revise',**f)
        self.complete(*self.task())
        self.assertEqual(self.doc()['round'],3)
        self.assertEqual(self.doc()['scenes'][1]['voice'],'这个样本只有一分钟。')
        self.ask('revise',next='caption',**self.fields())
        task,tag=self.task()
        self.assertEqual(set(task['input']),{'scenes'})
        self.assertNotIn(original['scenes'][3]['voice'],pack(task))
        self.complete(task,tag)
        self.assertNotIn(original['scenes'][3]['voice'],self.doc()['caption'])
        self.act('prepare',expected=400,**self.fields())
        self.act('prepare',finish='yes',**self.fields())
        self.assertEqual(len(self.doc()['export']),3)
        final=editor.payload(self.db,1)
        self.assertEqual(len(final['topics']),3)
        self.assertNotIn(original['scenes'][3]['voice'],pack(final))
        self.assertIn('已定稿',self.get('/draft').text)
        self.send('/draft/1/approve',400,version=self.ver(),confirm='yes',proof=digest(pack(final)))
        self.assertEqual(self.db.execute('SELECT count(*) FROM jobs').fetchone()[0],0)
        url=f'/edition/1/export/{self.ver()}'
        manifest=self.get(url).json
        self.assertEqual(manifest.pop('fingerprint'),digest(pack(manifest)))
        self.assertEqual(manifest['schema'],edition.SCHEMA)
        self.assertEqual(len(manifest['export']),3)
        self.assertNotIn('feedback',pack(manifest))
        self.assertNotIn('previous',pack(manifest))
        self.assertNotIn('comment',pack(manifest))
        self.act('back',confirm='yes',step='review')
        self.assertEqual(self.get(url).status_code,400)
        self.assertIn('连读口播',self.get('/draft').text)

    def test_manual_scope_and_bad_response(self):
        self.pick(1);self.pick(2)
        self.act('request',channel='manual',kind='explain')
        req=edition.unpack_job(edition.pending(self.db,1))
        self.assertIn('复制材料',self.get('/draft').text)
        response=simulate(req)
        self.act('import',expected=400,job=req['id'],response=pack(dict(response,request='expired')))
        self.act('import',expected=400,job=req['id'],response='{"x":1,"x":2}')
        self.act('import',job=req['id'],response=pack(response))
        self.assertIn('写进稿子',self.get('/draft').text)
        self.ask('write',include_B1='yes')
        task,tag=self.task()
        self.assertEqual(len(task['input']['blocks']),1)
        self.assertNotIn('R3',pack(task))
        self.complete(task,tag)
        self.assertEqual(len(self.doc()['scenes']),1)
        self.assertIn('逐镜审稿',self.get('/draft').text)

    def test_review_validation_and_concurrent_edit(self):
        self.begin()
        old=self.ver()
        for bad in [dict(decision_S1='pending'),dict(decision_S1='revise'),dict(feedback_S1='有问题'),
                    dict(evidence_S1='need'),dict(evidence_S1='P939'),dict(evidence_S1='pending')]:
            self.act('prepare',expected=400,finish='yes',**{**self.fields(),**bad})
            self.assertEqual(self.ver(),old)
        self.pick(1,False,409)
        self.act('scenes',**self.fields())
        self.act('scenes',expected=400,version=old,**self.fields())
        corrupt=self.fields()
        corrupt.update(decision_S2='revise',feedback_S2='短一点')
        self.ask('revise',**corrupt)
        task,tag=self.task()
        answer=simulate(task)
        answer['changes'][0]['id']='S1'
        before=self.doc()
        self.assertFalse(self.api('finish',dict(tag,result=answer))['accepted'])
        self.assertEqual(self.doc(),before)
        self.assertIsNone(edition.pending(self.db,1))
        self.assertIn('没有通过',self.get('/draft').text)

    def test_old_schema_upgrade_and_repeat_init(self):
        old=self.root/'old.sqlite'
        with sqlite3.connect(old) as db:
            for n,path in enumerate(sorted((ROOT/'migrations').glob('*.sql'))[:2],1):
                db.executescript(path.read_text(encoding='utf8'))
                db.execute(f'PRAGMA user_version={n}')
            db.execute("INSERT INTO issues(day,stage,title,script,updated) VALUES (?,'草稿','旧标题','旧口播',?)",(today(),now()))
            db.commit()
        db.close()
        self.assertEqual(backups.check_snapshot(old)['version'],2)
        db=connect(old)
        self.addCleanup(db.close)
        init(db);init(db)
        self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],3)
        self.assertEqual(editor.issue(db,1)['script'],'旧口播')
        self.assertFalse(db.execute('PRAGMA foreign_key_check').fetchall())
        self.assertIsNone(edition.row(db,1))

    def test_migrate_preserves_manual_sources_and_refuses_an_empty_target(self):
        from briefing.__main__ import main
        empty=self.root/'empty'
        with patch('sys.argv',['briefing','migrate']), patch('builtins.print'):
            with patch.dict(os.environ,BRIEF_DATA=str(empty)),self.assertRaises(Invalid):
                main()
            self.assertFalse((empty/'briefing.sqlite').exists())
            before=self.db.execute('SELECT * FROM sources ORDER BY id').fetchall()
            main()
            main()
            self.assertEqual(self.db.execute('SELECT * FROM sources ORDER BY id').fetchall(),before)

    def test_legacy_conversion_is_explicit_and_preserves_original(self):
        self.send('/event/2/topic')
        self.send('/draft/1/save',version=self.ver(),title='旧稿',script='以前手写的句子',caption='旧配文')
        self.pick(3,True,409)
        self.act('convert',expected=400)
        self.act('convert',confirm='yes')
        self.assertEqual(self.pick(3)['ids'],[2,3])
        self.assertIn('以前手写的句子',self.get('/draft').text)
        self.send('/draft/1/save',400,version=self.ver(),title='无效')
        self.assertEqual(self.get('/draft').status_code,200)

    def test_only_verified_selected_images_reach_export_and_backup(self):
        self.pick(2)
        image=Image.new('RGB',(480,320),'white')
        ImageDraw.Draw(image).rectangle((20,15,460,98),fill='navy')
        stream=io.BytesIO()
        image.save(stream,'PNG')
        data=stream.getvalue()
        sha=digest(data)
        form=dict(ref='R3',captured='2022-11-10T10:05',credit='演示出处')
        def attach(code,verified='',blob=data):
            self.act('attach',expected=code,**form,verified=verified,png=(io.BytesIO(blob),'image.png'))
        attach(400)
        attach(400,'yes',b'invalid')
        attach(303,'yes')
        attach(400,'yes')
        self.assertEqual(self.db.execute('select count(*) from edition_images').fetchone()[0],1)
        self.ask('explain',next='write')
        task,tag=self.task()
        self.assertEqual(task['input']['sources'][0]['images'],[{'id':'P1'}])
        self.assertNotIn(sha,pack(task))
        self.complete(task,tag)
        self.complete(*self.task())
        self.assertEqual(self.doc()['scenes'][0]['evidence'],'pending')
        self.act('prepare',expected=400,finish='yes',**{**self.fields(),'evidence_S1':'P2'})
        self.act('prepare',finish='yes',**{**self.fields(),'evidence_S1':'P1'})
        url=f'/edition/1/export/{self.ver()}'
        self.assertIn(sha,self.get(url).text)
        with self.get(url+'/image/'+sha) as response:
            self.assertEqual(response.data,data)
        self.assertEqual(self.get(url+'/image/'+('b'*64)).status_code,404)
        self.assertEqual(self.web.get(url,base_url=self.origin).status_code,403)
        self.assertEqual(self.web.get(url+'/image/'+sha,base_url=self.origin).status_code,403)
        sk=self.root/('test.dpapi' if os.name=='nt' else 'test.key')
        pub=self.root/'backup.pub'
        backups.keygen(sk,pub)
        result=backups.backup(pub,self.root/'outbox')
        restored=backups.restore(sk,self.root/'restored',self.root/'outbox'/result['file'])
        self.assertEqual(restored['counts']['edition_images'],1)
        self.assertEqual(restored['png_verified'],1)
        self.assertEqual(restored['counts']['jobs'],0)
        edition.path_for(sha).write_bytes(data+b'x')
        self.assertEqual(self.get(url).status_code,400)

    def test_an_unrelated_event_cannot_claim_an_image(self):
        self.pick(1);self.pick(2)
        self.ask('explain',next='write')
        task,tag=self.task()
        reply=simulate(task)
        reply['blocks'][0]['refs'].append('R3')
        with self.assertRaises(Invalid):
            writing.accept(task,reply,{})
        self.complete(task,tag)
        task,tag=self.task()
        reply=simulate(task)
        reply['scenes'][0]['ref']='R3'
        with self.assertRaises(Invalid):
            writing.accept(task,reply,self.doc())
        reply=simulate(task)
        reply['scenes'][0]['image']='P1'
        with self.assertRaises(Invalid):
            writing.accept(task,reply,self.doc())
        self.complete(task,tag)

    def test_guide_is_bound_to_unchanged_public_material(self):
        self.edit(2,'不公开这段话')
        self.send('/reading/2/guide')
        task,tag=self.task()
        self.assertNotIn('不公开这段话',pack(task))
        self.assertNotIn('https',pack(task))
        self.send('/reading/2/guide',expected=400)
        reply=simulate(task)
        self.assertTrue(self.api('finish',dict(tag,result=reply))['accepted'])
        self.assertFalse(self.api('finish',dict(tag,result=reply))['accepted'])
        self.assertIn('读中文译文',self.get('/event/2').text)
        self.send('/reading/2/guide')
        task,tag=self.task()
        self.db.execute("UPDATE items SET withdrawn=1 WHERE id=3")
        self.complete(task,tag,False)
        self.assertNotIn('读中文译文',self.get('/event/2').text)

    def test_pause_and_cancel_reject_all_late_results(self):
        self.pick(2)
        self.ask('explain')
        task,tag=self.task()
        self.act('cancel',job=task['id'])
        self.complete(task,tag,False)
        self.ask('explain')
        task,tag=self.task()
        self.send('/settings/pause_desktop')
        self.complete(task,tag,False)
        self.assertTrue(reader.paused(self.db))
        self.assertIsNone(self.api('next',{})['task'])
        self.send('/settings/resume_desktop')
        self.assertFalse(reader.paused(self.db))
        self.assertEqual(os.environ['BRIEF_ALLOW_API'],'off')
        self.ask('explain')
        task,tag=self.task()
        self.db.execute("UPDATE edition_requests SET lease_until='2000-01-01' WHERE id=?",(task['id'],))
        self.assertIsNone(self.api('next',{})['task'])
        self.complete(task,tag,False)
        self.assertIsNone(edition.pending(self.db,1))
        self.assertEqual(edition.row(self.db,1)['step'],'pick')

    def test_browser_recovers_after_station_disconnect_without_new_work(self):
        self.pick(1)
        self.ask('explain')
        task,tag=self.task()
        self.send('/reading/2/guide')
        self.db.execute("UPDATE edition_requests SET lease_until='2000-01-01' WHERE id=?",(task['id'],))
        self.db.execute("UPDATE reading_requests SET created='2000-01-01'")
        self.api('presence',{})
        self.assertFalse(self.get('/edition/1/state').json['active'])
        self.assertFalse(reader.active(self.db))
        self.complete(task,tag,False)
        self.assertIsNone(self.api('next',{})['task'])

    def test_shuffled_model_output_still_numbers_scenes_by_chosen_order(self):
        for n in (3,1,4):
            self.pick(n)
        self.ask('explain',next='write')
        self.complete(*self.task())
        task,tag=self.task()
        result=simulate(task)
        result['scenes'].reverse()
        self.assertTrue(self.api('finish',dict(tag,result=result))['accepted'])
        rows=self.doc()['scenes']
        self.assertEqual([s['id'] for s in rows],['S1','S2','S3'])
        self.assertEqual([s['ref'] for s in rows],['R4','R2','R5'])

    def test_limit_and_separate_order(self):
        s=self.db.execute('SELECT * FROM sources LIMIT 1').fetchone()
        with tx(self.db):
            for n in range(9):
                store_item(self.db,s,dict(title=f'Topic {n}',uid=digest(str(n)),url=f'https://example.org/unit/{n}',
                           published=now(),modified=None,excerpt=str(n)*5),now())
        ids=[r[0] for r in self.db.execute('SELECT id FROM events ORDER BY id')]
        self.assertEqual(len(ids),13)
        for e in reversed(ids[1:]):
            self.pick(e)
        self.pick(ids[0],code=409)
        self.assertEqual(edition.selection(self.db)['ids'],list(reversed(ids[1:])))

    def test_bridge_text_scope_and_fixed_cli(self):
        self.pick(2)
        self.ask('explain')
        task,tag=self.task()
        self.assertFalse(self.api('next',{})['task'])
        for field in ('url','path','command','token','raw_png'):
            other=json.loads(pack(task))
            other['input']['sources'][0][field]='ignored'
            with self.assertRaises(copydesk.AssistantError):
                copydesk.prepare(other)
        with patch.dict(os.environ,OPENAI_API_KEY='fake',CODEX_API_KEY='fake',BRIEF_OWNER='private-note'):
            self.assertFalse({'OPENAI_API_KEY','CODEX_API_KEY','BRIEF_OWNER'} & set(copydesk.env()))
        cmd=copydesk.command('codex.exe')
        for flag in ('read-only','--ephemeral','--ignore-user-config','--output-schema','shell_tool','apps','plugins'):
            self.assertIn(flag,cmd)
        self.assertFalse(set(cmd) & {'--trust','--dangerously-bypass-approvals-and-sandbox'})
        self.assertEqual(cmd[-1],'-')
        self.complete(task,tag)

    def test_public_example_and_stale_export(self):
        data=json.loads((ROOT/'docs/examples/editorial-v1.json').read_text(encoding='utf-8'))
        self.assertEqual(data.pop('fingerprint'),digest(pack(data)))
        self.assertEqual(data['schema'],edition.SCHEMA)
        self.begin()
        self.act('prepare',finish='yes',**self.fields())
        url=f'/edition/1/export/{self.ver()}'
        self.assertEqual(set(self.get(url).json),set(data)|{'fingerprint'})
        self.send('/reading/2/check',revision=1,previous='',verdict='wrong')
        self.assertEqual(self.get(url).status_code,400)
        self.assertIn('素材有更新',self.get('/draft').text)
