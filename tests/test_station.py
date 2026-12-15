"""Loopback transmission, real worker, interrupted downloads and version changes.
The database, backup and export directory exist only inside TemporaryDirectory.
"""
import json,os,socket,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch
from waitress import create_server
from briefing import editor,backups
from briefing.core import connect,init,Invalid,ROOT,tx,digest,pack,now
from briefing.events import import_sources,store_item,mark_change
from briefing.web import create_app
from studio.client import Client,work,validate
from studio.render import produce

class Station(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp=Path(d.name)
        self.dbpath=self.tmp/'state'
        self.out=self.tmp/'deliveries'
        env=patch.dict(os.environ,dict(BRIEF_DATA=str(self.dbpath),BRIEF_PRODUCTION='0',BRIEF_ALLOW_API='off'))
        env.start();self.addCleanup(env.stop)
        os.environ.pop('INVOCATION_ID',None)
        c=self.db=connect();self.addCleanup(c.close)
        init(c);import_sources(c,ROOT/'sources.opml')
        with tx(c):
            src=c.execute('select * from sources where id=1').fetchone()
            store_item(c,src,dict(uid=digest('item1'),title='仅供测试',excerpt='临时内容',url='https://example.org/worker',published=now(),modified=None,posts=[]),now())
            self.i=editor.add_topic(c,1)
            editor.save(c,self.i,1,dict(title='隔离测试，不得发布',mode='cards',script='模拟网络断线。验证完成的作品只交付一次。\n复核原文。',caption='本条只在测试数据库中留存。',viewpoint=''))
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        app=create_app(local=True,port=port)
        self.origin=f'http://127.0.0.1:{port}'
        server=create_server(app,host='127.0.0.1',port=port,threads=2)
        closing=threading.Event()
        def loop():
            while not closing.is_set():
                server.asyncore.loop(timeout=.03,map=server._map,count=1)
        thread=threading.Thread(target=loop,daemon=True);thread.start()
        def stop():
            closing.set()
            server.pull_trigger()
            thread.join(timeout=3)
            server.task_dispatcher.shutdown()
            server.asyncore.close_all(map=server._map)
            server.close()
            self.assertFalse(thread.is_alive())
        self.addCleanup(stop)
        self.cli=Client(self.origin,allow_local=True)
    def approve(self):
        with tx(self.db):
            editor.approve(self.db,self.i,2,digest(pack(editor.payload(self.db,self.i))))
    def test_ack_backup_after_verified_restore(self):
        key=self.tmp/('sk.dpapi' if os.name=='nt' else 'sk.key')
        pub=self.tmp/'pub'
        backups.keygen(key,pub)
        meta=backups.backup(pub,self.dbpath/'outbox')
        name=meta['file']
        self.assertEqual(self.cli.sync(self.out)[0]['verified'],False)
        self.assertEqual(self.cli.request('/api/backups')['receipts'],{})
        with self.assertRaises(Invalid):
            self.cli.request('/api/backups/'+name+'/verified',dict(integrity='ok',sha256='0'*64))
        self.assertEqual(self.cli.sync(self.out,key)[0]['verified'],True)
        self.assertEqual(self.cli.request('/api/backups')['receipts'][name]['sha256'],meta['sha256'])
        self.assertEqual(self.cli.sync(self.out,key),[])
        self.assertTrue(self.cli.sync(self.tmp/'second',key)[0]['verified'])
        self.assertEqual(self.db.execute("SELECT count(*) FROM audit WHERE action='Windows 已恢复校验'").fetchone()[0],1)
        con=self.cli.connection()
        try:
            con.request('GET','/ops');r=con.getresponse()
            self.assertEqual(r.status,200)
            self.assertIn('Windows 已校验',r.read().decode())
        finally:con.close()
    @unittest.skipUnless(os.name=='nt','Uses Windows fonts')
    def test_offline_continue_reconnect_one_export(self):
        count=[]
        def make(data,target,test):
            count.append(target)
            return produce(data,target,test)
        self.assertIn('没有待领取',work(self.cli,self.out,make))
        self.approve()
        self.assertEqual(editor.issue(self.db,self.i)['stage'],'待领取')
        with patch.object(self.cli,'check',side_effect=ConnectionResetError):
            with self.assertRaises(ConnectionResetError):work(self.cli,self.out,make)
        self.assertEqual(editor.issue(self.db,self.i)['stage'],'制作中')
        self.assertEqual(len(count),1)
        with patch.object(self.cli,'finish',side_effect=ConnectionResetError):
            with self.assertRaises(ConnectionResetError):work(self.cli,self.out,make)
        again=Client(self.origin,allow_local=True)
        folder=Path(work(again,self.out,make))
        self.assertEqual(editor.issue(self.db,self.i)['stage'],'待审片')
        self.assertTrue((folder/'wechat.png').is_file())
        self.assertFalse((folder/'brief.mp4').exists())
        self.assertIn('没有待领取',work(again,self.out,make))
        self.assertEqual(len(count),1)
        self.assertEqual(len([p for p in self.out.iterdir() if p.is_dir()]),1)
    @unittest.skipUnless(os.name=='nt','Uses Windows fonts')
    def test_withdrawal_during_render(self):
        self.approve()
        def make(data,target,test):
            produce(data,target,test)
            with tx(self.db):mark_change(self.db,1,'测试撤回')
        with self.assertRaises(Invalid):work(self.cli,self.out,make)
        self.assertEqual(editor.issue(self.db,self.i)['stage'],'草稿')
        self.assertFalse(any(p for p in self.out.iterdir() if p.is_dir() and not p.name.startswith('.')))
        self.assertIsNone(self.cli.claim('station002'))
    def test_worker_is_not_a_shell(self):
        d=editor.payload(self.db,self.i)
        self.assertEqual(validate(d),d)
        for obj in [dict(d,command='test'),dict(d,day='../bad'),dict(d,version=False),dict(d,mode='custom'),dict(d,title='x\x00')]:
            with self.assertRaises(Invalid):validate(obj)
        d['topics'][0]['sources'][0]['url']='file:///etc/passwd'
        with self.assertRaises(Invalid):validate(d)
        for host in ['http://127.0.0.1:8767','https://x.example.org','https://x.tail.ts.net@example.org','https://x.tail.ts.net/a']:
            with self.assertRaises(Invalid):Client(host)

if __name__=='__main__':unittest.main()
