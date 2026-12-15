import io, os, unittest, tempfile, json, sqlite3, socket, zipfile, threading, time
from pathlib import Path
from unittest.mock import patch, Mock
from datetime import datetime,timedelta
from PIL import Image, ImageDraw
from briefing.core import *
from briefing.events import import_sources,add_post,mark_change,store_item,classify
from briefing.safeurl import normalize, resolved, allowed_ip, fetch, FetchError
from briefing.collector import parse,ingest,collect,tick
from briefing import editor,evidence,backups,model
from briefing.web import create_app

class Desk(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder=Path(self.tmp.name)
        m=patch.dict(os.environ,{'BRIEF_DATA':str(self.folder/'data'),'BRIEF_ALLOW_API':'off',
          'BRIEF_OWNER':'owner@example.org','BRIEF_HOST':'news.sandbox.ts.net','BRIEF_PRODUCTION':'0'})
        m.start();self.addCleanup(m.stop)
        self.c=c=connect()
        self.addCleanup(c.close);init(c)
        self.assertEqual(import_sources(c,ROOT/'sources.opml'),19)
        self.s=self.one("SELECT * FROM sources WHERE id=1")
        self.now=now()
        self.app=create_app()
        self.app.testing=True
        self.client=self.app.test_client()
        self.base='https://news.sandbox.ts.net'
        self.headers={'Tailscale-User-Login':'owner@example.org'}
        self.csrf=setting(c,'csrf')
    def one(self,q,*p):
        return self.c.execute(q,p).fetchone()
    def n(self,table):
        return self.one(f'select count(*) from {table}')[0]
    def post(self,url,**data):
        return self.client.post(url,base_url=self.base,headers=self.headers,data={'_csrf':self.csrf,**data})
    def get(self,url):
        return self.client.get(url,base_url=self.base,headers=self.headers)
    def item(self,n=1):
        return dict(title=f"Source entry number {n}",url=f"https://example.org/posts/{n}",uid=digest(str(n)),
          published=self.now,modified=None,excerpt="RSS content "+str(n),posts=[])
    def insert(self,n=1):
        with tx(self.c):
            store_item(self.c,self.s,self.item(n),self.now)
            return self.one("SELECT event_id FROM items WHERE external_id=?",digest(str(n)))[0]
    def draft(self):
        e=self.insert()
        with tx(self.c):
            iid=editor.add_topic(self.c,e)
            editor.save(self.c,iid,1,dict(title='离线测试',script='仅用于隔离测试。',viewpoint='测试意见',caption='测试说明',mode='video'))
        return iid
    def approve(self,iid):
        with tx(self.c):
            editor.approve(self.c,iid,editor.issue(self.c,iid)['version'],digest(pack(editor.payload(self.c,iid))))
    def test_migration_and_opml_idempotent(self):
        init(self.c)
        self.assertEqual(import_sources(self.c,ROOT/'sources.opml'),0)
        self.assertEqual(self.n('sources'),19)
        self.assertEqual(self.one('pragma integrity_check')[0],'ok')
        self.assertEqual(self.one('select include_words from sources where id=13')[0],'Muse')
    def test_calendar(self):
        dt=datetime(2026,12,15,20,0,tzinfo=BJ)
        self.assertEqual(slots(TIMES,dt,False),dt)
        self.assertEqual([t.hour for t in slots(TIMES,dt)],[8,13,20])
        self.assertEqual(slots(TIMES,dt)[0].day,16)
        for x in ('12:00,12:00,19:00','00:61,08:20,12:55','1:00','01:01,02:02,03:03,04:04'):
            with self.assertRaises(Invalid):slots(x)
    def test_catchup_once(self):
        with patch('briefing.collector.fetch',side_effect=AssertionError('no network')):
            self.c.execute('UPDATE sources SET enabled=0')
            tick(self.c);tick(self.c)
            self.assertEqual(self.n('runs'),1)
            put(self.c,'paused','1');put(self.c,'slot','')
            tick(self.c)
            self.assertEqual(self.n('runs'),1)
    def test_public_only(self):
        for bad in ('http://example.org/','https://127.0.0.1','https://[::1]/','https://169.254.169.254/latest/',
                    'https://user:pw@example.org','https://x.local/a','ftp://example.org','https://x.com:444/','https://localhost',
                    'https://x.com\\@example.org','https://abc.lan','https://192.168.0.1','https://100.85.20.1'):
            with self.assertRaises(Invalid,msg=bad):normalize(bad)
        for ip in ('0.0.0.0','10.0.0.1','127.2.3.4','::1','fd00::1','169.254.169.254','192.168.0.2','100.64.0.1','::ffff:127.0.0.1','168.63.129.16','224.0.0.1','2002:7f00:1::'):
            self.assertFalse(allowed_ip(ip),ip)
        with patch('socket.getaddrinfo',return_value=[(0,0,0,0,('8.8.8.8',443)),(0,0,0,0,('127.0.0.1',443))]):
            with self.assertRaises(Invalid):resolved('example.org')
    def test_no_internal_redirect(self):
        response=Mock(status=302)
        response.getheader.return_value='https://169.254.169.254/'
        with patch('briefing.safeurl.resolved',return_value=['8.8.8.8']),patch('http.client.HTTPSConnection') as con:
            con.return_value.getresponse.return_value=response
            with self.assertRaises(Invalid):fetch('https://example.org/')
            self.assertEqual(con.call_count,1)
    def test_feed_is_data(self):
        for bad in (b'<html><title>Access denied</title></html>',b'<!DOCTYPE rss [<!ENTITY x "x">]><rss/>',b'file:///etc/passwd',b''):
            with self.assertRaises(Invalid):parse(bad,'https://example.org/feed')
    def test_changelog_and_duplicate_revisions(self):
        content=b'<rss version="2.0"><channel><title>News</title>'+b''.join(
          f'<item><title>Product release notes for December 10, 2026</title><link>https://example.org/log?utm_source=test#{k}</link><guid>{k}</guid><description>{k}</description></item>'.encode()
          for k in ['A','B','C'])+b'</channel></rss>'
        def reader(*args):
            return dict(code=200,url=self.s['url'],body=content,etag=None,modified=None)
        a=collect(self.c,1,transport=reader,log=False)[0]
        b=collect(self.c,1,force=True,transport=reader,log=False)[0]
        self.assertEqual((a['added'],b['added'],b['repeats'],b['changed'],self.n('events')),(3,0,3,0,3))
        self.assertEqual(tuple(self.one('SELECT added,repeats,changed FROM checks WHERE run_id=2')),(0,3,0))
        self.assertEqual(self.one('select url from items where id=1')[0],'https://example.org/log#A')
        self.assertIsNone(self.one('select published from items where id=1')[0])
        content=content.replace(b'<description>A',b'<description>new')
        r=collect(self.c,1,transport=reader,log=False)[0]
        self.assertEqual((r['changed'],r['repeats'],self.n('item_versions')),(1,2,1))
        self.assertTrue(self.one("select needs_review from events where id=1")[0])
    def test_atom_no_date_fabrication_and_withdrawal(self):
        xml=b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>id1</id><title>Release</title><link href="https://example.org/orig"/><updated>2026-04-10T09:00:00Z</updated></entry></feed>'
        p=parse(xml,'https://example.org/feed')
        self.assertIsNone(p[0][0]['published'])
        self.assertIsNotNone(p[0][0]['modified'])
        ingest(self.c,self.s,p,self.now)
        p=parse(b'<feed xmlns="http://www.w3.org/2005/Atom" xmlns:at="http://purl.org/atompub/tombstones/1.0"><at:deleted-entry ref="id1" when="2026-04-11T00:00:00Z"/></feed>','https://example.org/feed')
        ingest(self.c,self.s,p,self.now)
        self.assertEqual(self.one("select withdrawn from items")[0],1)
    def test_first_limit_and_update(self):
        entries=[self.item(i) for i in range(13)]
        stats,_=ingest(self.c,self.s,(entries,[],0),self.now)
        self.assertEqual(stats['added'],8)
        s=dict(self.s);s['last_ok']=now()
        stats,_=ingest(self.c,s,([self.item(22)]+entries,[],0),now())
        self.assertEqual((stats['added'],stats['repeats'],self.n('items')),(1,8,9))
    def test_one_event_multiple_sources(self):
        self.insert()
        s=self.one('select * from sources where id=2')
        store_item(self.c,s,self.item(),self.now)
        self.assertEqual((self.n('items'),self.n('events')),(2,1))
    def test_reading_notes_never_replace_sources(self):
        from briefing.notes import add_notes
        self.insert()
        note=dict(self.one("select url,content_hash from items where id=1"))
        note.update(heading='中文标题演练',intro='导读甲',check='复核原始资料')
        p=self.folder/'n.json'
        p.write_text(json.dumps([note,dict(note,url='https://example.org/not-this')]),encoding='utf8')
        self.assertEqual(add_notes(self.c,p),dict(imported=1,skipped=1))
        self.assertEqual(add_notes(self.c,p),dict(imported=0,skipped=2))
        self.assertIn('中文标题演练',self.get('/').text)
        self.assertIn('导读甲',self.get('/?q=中文标题演练').text)
        self.assertIn('复核原始资料',self.get('/event/1').text)
        self.assertIn('Source entry number 1',self.get('/event/1').text)
        self.assertEqual(self.n('analysis'),0)
        updated=self.item()
        updated['excerpt']='changed'
        with tx(self.c):store_item(self.c,self.s,updated,now())
        self.assertNotIn('导读甲',self.get('/').text)
        self.assertNotIn('导读甲',self.get('/event/1').text)
    @unittest.skipUnless(os.name=='nt','DPAPI is Windows-only')
    def test_user_held_key_round_trip(self):
        from studio.recovery import encode_recovery,decode_recovery,import_key
        sk=self.folder/'trial.dpapi'
        pub=self.folder/'trial.pub'
        backups.keygen(sk,pub)
        phrase=secrets.token_urlsafe(18)
        recovery=self.folder/'test-recovery.pem'
        blob=encode_recovery(sk,phrase)
        self.assertTrue(blob.startswith(b'-----BEGIN ENCRYPTED PRIVATE KEY-----'))
        recovery.write_bytes(blob)
        self.assertNotIn(backups.private(sk).private_bytes_raw(),blob)
        with self.assertRaises(Invalid):decode_recovery(blob,phrase+'?')
        with self.assertRaises(Invalid):encode_recovery(sk,'')
        another=self.folder/'import'
        self.assertEqual(import_key(recovery,another,phrase),digest(pub.read_bytes()))
        self.assertEqual(backups.private(another/'briefing-backup.dpapi').private_bytes_raw(),backups.private(sk).private_bytes_raw())
        with self.assertRaises(Invalid):import_key(recovery,another,phrase)
    def test_private_all_routes(self):
        self.insert()
        for url in ['/','/ops','/sources','/posts','/draft','/event/1','/health','/static/mark.svg','/shot/1','/export/1',
                    '/api/session','/api/backups','/rss','/api/backups/file.abk','/archive','/missing']:
            for ident in ('','someone@example.org','owner@example.org, bad','different'):
                r=self.client.get(url,base_url=self.base,headers={'Tailscale-User-Login':ident})
                self.assertEqual(r.status_code,403,(url,ident))
            self.assertEqual(self.client.get(url,base_url=self.base,headers=self.headers,environ_overrides={'REMOTE_ADDR':'100.80.5.1'}).status_code,403)
        self.assertEqual(self.client.get('/',base_url='https://other.example.org',headers=self.headers).status_code,403)
        self.assertEqual(self.get('/').status_code,200)
        self.assertEqual(self.get('/health').json['mode'],'private')
        self.assertEqual(self.client.post('/settings/pause',base_url=self.base,headers=self.headers).status_code,403)
        self.assertEqual(self.client.post('/settings/pause',data={'_csrf':self.csrf},base_url=self.base,headers={**self.headers,'Origin':'https://other.example.org'}).status_code,403)
    def test_add_to_today_native_form_and_save(self):
        # A native form POST with no-referrer can send Origin: null. Flask's
        # test client never computes this from the document, so check both.
        eid = self.insert()
        action = f'/event/{eid}/topic'
        browser = {**self.headers, 'Origin': self.base, 'Sec-Fetch-Site': 'same-origin',
                   'Sec-Fetch-Mode': 'navigate', 'Sec-Fetch-Dest': 'document'}
        for path in ('/', f'/event/{eid}'):
            page = self.get(path)
            self.assertEqual(page.status_code, 200)
            self.assertEqual(page.headers['Referrer-Policy'], 'same-origin')
            self.assertNotIn('name="referrer"', page.text.lower())
            form = page.text.split(f'<form method="post" action="{action}"', 1)[1].split('</form>', 1)[0]
            self.assertIn('加入今日稿', form)
            self.assertIn(f'name="_csrf" value="{self.csrf}"', form)
            if path != '/':
                self.assertIn('rel="noopener noreferrer nofollow"', page.text)
            reply = self.client.post(action, base_url=self.base, headers=browser, data={'_csrf': self.csrf})
            self.assertEqual((reply.status_code, reply.location), (303, '/draft/1'))
            draft = self.get(reply.location)
            self.assertIn('已加入今日稿，可继续编辑', draft.text)
            self.assertEqual(draft.headers['Referrer-Policy'], 'same-origin')
        self.assertEqual((self.n('issues'), self.n('issue_events'), self.n('jobs')), (1, 1, 0))
        save = self.client.post('/draft/1/save', base_url=self.base, headers=browser,
                                data={'_csrf': self.csrf, 'version': '1', 'title': '测试稿', 'script': '示例'})
        self.assertEqual((save.status_code, save.location), (303, '/draft/1'))
        self.assertEqual(tuple(self.one('SELECT version,stage,title FROM issues')), (2, '草稿', '测试稿'))
        self.assertEqual(self.n('jobs'), 0)

    def test_topic_rejects_untrusted_origins_and_missing_credentials(self):
        action = f'/event/{self.insert()}/topic'
        browser = {**self.headers, 'Origin': self.base, 'Sec-Fetch-Site': 'same-origin'}
        for change, token in [
            ({'Origin': 'null'}, self.csrf), ({'Origin': 'https://example.org'}, self.csrf),
            ({'Sec-Fetch-Site': 'cross-site'}, self.csrf), ({'Sec-Fetch-Site': 'same-site'}, self.csrf),
            ({'Tailscale-User-Login': ''}, self.csrf), ({}, None), ({}, 'wrong')]:
            r = self.client.post(action, base_url=self.base, headers={**browser, **change},
                                 data={} if token is None else {'_csrf': token})
            self.assertEqual(r.status_code, 403, change)
        self.assertEqual((self.n('issues'), self.n('issue_events'), self.n('jobs')), (0, 0, 0))

    def test_render_and_manual_edits(self):
        self.draft()
        for url in ('/','/?cat=guide','/?q=Source','/ops','/sources','/posts','/draft','/draft/1','/event/1'):
            self.assertEqual(self.get(url).status_code,200,url)
        self.assertEqual(self.post('/event/1/edit',title='<script>bad()</script>',revision='1',category='review',personal='my note').status_code,303)
        self.assertNotIn(b'<script>bad()',self.get('/event/1').data)
        self.assertEqual(self.post('/source/1/toggle').status_code,303)
        self.assertEqual(self.post('/source/1/remove').status_code,303)
        self.assertEqual(self.post('/source/1/restore').status_code,303)
        self.assertEqual(self.n('items'),1)
    def test_approval_revisions_limit_skip(self):
        iid=self.draft()
        self.assertIsNone(editor.claim(self.c,'client101'))
        self.assertEqual(self.get('/export/1').status_code,400)
        with self.assertRaises(Invalid):
            editor.approve(self.c,iid,1,'invalid')
        self.approve(iid)
        self.assertEqual(self.get('/export/1').status_code,200)
        self.assertEqual(self.get('/draft').status_code,200)
        j=editor.claim(self.c,'client101')
        self.assertEqual(j,editor.claim(self.c,'client101'))
        self.assertIsNone(editor.claim(self.c,'client202'))
        with tx(self.c):
            mark_change(self.c,1,'来源有更新')
        self.assertEqual(editor.issue(self.c,iid)['stage'],'草稿')
        with self.assertRaises(Invalid):
            editor.finish(self.c,j['job'],j['lease'],{})
        self.assertIsNone(editor.claim(self.c,'client101'))
        with tx(self.c):
            editor.skip(self.c,iid,3)
        self.assertIsNone(editor.claim(self.c,'client101'))
        with self.assertRaises(Invalid):editor.add_topic(self.c,1)
        self.assertEqual(self.n('issues'),1)
    def test_three_topic_cap(self):
        for eid in range(1,5):self.insert(eid)
        for eid in range(1,4):editor.add_topic(self.c,eid)
        with self.assertRaises(Invalid):editor.add_topic(self.c,4)
        self.assertEqual(self.n('issue_events'),3)
        self.assertEqual(self.n('issues'),1)
    def test_artifacts_retry_and_review(self):
        i=self.draft();self.approve(i)
        job=editor.claim(self.c,'studio_abc')
        self.c.execute("update jobs set lease_until='2000-01-01'")
        replacement=editor.claim(self.c,'studio_002')
        result=dict(hash=job['hash'],manifest='f'*64,seconds=155.8)
        with self.assertRaises(Invalid):editor.finish(self.c,job['job'],job['lease'],result)
        lease=replacement['lease']
        with self.assertRaises(Invalid):editor.finish(self.c,job['job'],lease,dict(result,seconds=180))
        editor.finish(self.c,job['job'],lease,result)
        editor.finish(self.c,job['job'],lease,result)
        self.assertEqual(self.get('/draft').status_code,200)
        editor.review(self.c,i,2,True,'ok')
        self.assertIsNone(editor.claim(self.c,'studio_abc'))
        self.assertEqual(editor.issue(self.c,i)['stage'],'审片通过')
        self.assertEqual(self.n('jobs'),1)
    def test_zero_budget(self):
        model.queue(self.c,self.insert())
        with patch('briefing.model.api',side_effect=AssertionError('no model access')):
            self.assertIn('零预算',model.process(self.c))
        self.assertEqual(model.balance(self.c),0)
        self.assertEqual(self.one('select state from analysis')[0],'等待中')
    def test_model_budget_and_stop(self):
        model.queue(self.c,self.insert())
        path=self.folder/'mock.key';path.write_text('fake-test-only')
        if os.name!='nt':path.chmod(0o600)
        with patch.dict(os.environ,{'BRIEF_ALLOW_API':'explicit','BRIEF_KEY_FILE':str(path),'BRIEF_BILLING_CHECKED':'yes',
                                    'BRIEF_APPROVED_MICRO_USD':'1','BRIEF_BUDGET_UNTIL':'2099-01-01T00:00:00+00:00'}):
            fake=Mock(side_effect=TimeoutError)
            self.assertIn('不足',model.process(self.c,fake));fake.assert_not_called()
            os.environ['BRIEF_APPROVED_MICRO_USD']='500000'
            model.process(self.c,fake)
            self.assertGreater(model.balance(self.c),0)
            self.assertEqual(setting(self.c,'model_stop'),'1')
            model.process(self.c,fake);self.assertEqual(fake.call_count,1)
    def test_preview_is_opt_in_not_evidence(self):
        from briefing.preview import preview
        url='https://x.com/TestAccount/status/432154321'
        tw=url.replace('x.com','twitter.com')
        p=add_post(self.c,url,'测试')
        html='<blockquote class="twitter-tweet"><p lang="en">one &amp; <a href="https://example.org">two</a></p>— example (@TestAccount) <a href="'+tw+'?ref_src=twsrc">May 2, 2025</a></blockquote>'
        payload=dict(type='rich',author_name='Demo',url=tw,author_url='https://twitter.com/TestAccount',provider_name='Twitter',html=html)
        def reader(link,**kw):
            self.assertTrue(link.startswith('https://publish.x.com/oembed?'))
            self.assertEqual(kw['single_host'],'publish.x.com')
            return dict(code=200,mime='application/json',body=json.dumps(payload).encode())
        result=preview(url,reader)
        self.assertEqual(result['body'],'one & two')
        self.assertEqual(result['date'],'May 2, 2025')
        with patch('briefing.preview.preview',return_value=result) as check:
            self.assertEqual(self.get('/post/1').status_code,200)
            check.assert_not_called()
            screen=self.post('/post/1/preview')
            self.assertIn('one &amp; two',screen.text)
            check.assert_called_once_with(url)
        with patch('briefing.preview.preview',side_effect=TimeoutError):
            self.assertIn('没有可核对的预览',self.post('/post/1/preview').text)
        for bad in ['<h1>login</h1>',html+'<script>x()</script>',html.replace('432154321','3456789'),html.replace('one','Log in to X')]:
            payload['html']=bad
            with self.assertRaises(Invalid):preview(url,reader)
        self.assertEqual(self.n('shots'),0)
        self.assertEqual(self.one('select state from posts where id=?',p)[0],'待核实')
    def test_evidence_and_recover(self):
        e=self.insert()
        link='https://x.com/OpenAI/status/1234567890123456789'
        p=add_post(self.c,link,'离线测试',e)
        self.assertEqual(p,add_post(self.c,link+'?s=1','测试'))
        with self.assertRaises(Invalid):add_post(self.c,'https://x.com/other/status/1234567890123456789','测试')
        for bad in [b'PNG',b'<html>denied</html>']:
            with self.assertRaises(Invalid):evidence.read_png(bad)
        img=Image.new('RGB',(560,320),'white')
        buf=io.BytesIO();img.save(buf,'PNG')
        with self.assertRaises(Invalid):evidence.read_png(buf.getvalue())
        draw=ImageDraw.Draw(img);draw.rectangle((20,20,490,290),fill='navy')
        draw.text((100,100),'OFFLINE TEST ONLY',fill='white')
        out=io.BytesIO();img.save(out,'PNG')
        evidence.upload(self.c,p,out.getvalue(),'2025-01-02T12:00')
        form=dict(state='本人已核对',check_url=link,body='Something went wrong',posted='2025-01-01T12:00',shot=1,visible='yes',verified='yes')
        with self.assertRaises(Invalid):evidence.assess(self.c,p,form)
        self.assertEqual(self.one('select state from posts')[0],'待核实')
        with self.assertRaises(Invalid):evidence.assess(self.c,p,dict(form,body='test',check_url=link.replace('OpenAI','other')))
        self.assertEqual(self.get('/post/1').status_code,200)
        with self.get('/shot/1') as r:self.assertEqual(r.status_code,200)
        sk=self.folder/('test.dpapi' if os.name=='nt' else 'test.key')
        pub=self.folder/'test.pub'
        backups.keygen(sk,pub)
        result=backups.backup(pub,self.folder/'outbox')
        src=self.folder/'outbox'/result['file']
        restored=backups.restore(sk,self.folder/'check',src)
        self.assertEqual(restored['png_verified'],1)
        self.assertEqual(restored['counts'],result['counts'])
        with self.assertRaises(Invalid):backups.restore(sk,self.folder/'check',src)
        corrupt=bytearray(src.read_bytes());corrupt[-3]^=1
        bad=self.folder/'bad.abk';bad.write_bytes(corrupt)
        with self.assertRaises(Invalid):backups.restore(sk,self.folder/'check2',bad)
        self.assertFalse((self.folder/'check2').exists())
        self.assertEqual(self.one('pragma integrity_check')[0],'ok')
if __name__=='__main__':unittest.main()
