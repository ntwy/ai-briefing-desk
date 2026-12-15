"""Checks use synthetic identities and temporary keys. No system settings or remote login."""
import json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
from briefing import backups
from briefing.core import Invalid, connect, init, ROOT
from briefing.events import import_sources
from studio import operator, window, restore_copy

class Access(unittest.TestCase):
    def setUp(self):
        self.binding={'server_id':'server','client_id':'pc','server_ip':'100.70.0.12','client_ip':'100.70.0.13'}
        self.status={'BackendState':'Running','Self':{'ID':'pc','UserID':42,'TailscaleIPs':['100.70.0.13']},
                     'Peer':{'n':{'ID':'server','UserID':42,'TailscaleIPs':['100.70.0.12'],'Online':True}}}
    def validate(self):
        with patch('studio.operator.subprocess.check_output',return_value=json.dumps(self.status).encode()):
            operator._check(self.binding)
    def test_same_devices_only(self):
        self.validate()
        targets=[(self.status,'BackendState','Stopped'),(self.status['Self'],'ID','other-pc'),
                 (self.status['Self'],'Tags',['tag:shared']),(self.status['Self'],'TailscaleIPs',['100.70.2.44']),
                 (self.status['Peer']['n'],'UserID',22),(self.status['Peer']['n'],'Online',False),
                 (self.status['Peer']['n'],'Tags',['tag:shared']),(self.status['Peer']['n'],'ID','other-server'),
                 (self.status['Peer']['n'],'TailscaleIPs',['100.71.1.10'])]
        for record,k,v in targets:
            with self.subTest(field=k,value=v),patch.dict(record,{k:v}),self.assertRaises(Invalid):
                self.validate()
    def test_fixed_actions_only(self):
        with patch('studio.operator._call') as call:
            for name in ('','shutdown','backup extra','start-analysis','status\nstatus','upload'):
                with self.assertRaises(Invalid):operator.execute(name)
            call.assert_not_called()
            call.return_value=(0,'briefing-web.service active\nbriefing-collect.timer inactive\nbriefing-backup.timer active\nBRIEFING_OPERATOR_OK\n')
            text=operator.execute('status')
            self.assertIn('采集调度　已停止',text)
            self.assertIn('每日备份　运行中',text)
            call.return_value=(64,'')
            with self.assertRaises(Invalid):operator.execute('backup')
    def test_window_isolation(self):
        path=Path('test profile')
        host='briefing-news.unit.ts.net'
        original='localhost;*.example.invalid;127.0.0.1'
        args=window.arguments(path,'https://'+host,'127.0.0.1:8181',original)
        self.assertIn('--user-data-dir='+str(path/'news-chrome'),args)
        self.assertIn('--app=https://'+host+'/',args)
        self.assertIn('--proxy-bypass-list='+original+';'+host,args)
        self.assertIn('--proxy-server=http://127.0.0.1:8181',args)
        self.assertFalse(any(s.startswith('--proxy-') for s in window.arguments(path,'https://'+host,'',original)))
        self.assertNotIn('--no-sandbox',args)
        self.assertNotIn('--ignore-certificate-errors',args)
        self.assertNotIn('--disable-web-security',args)
        self.assertEqual(args,window.arguments(path,'https://'+host,'127.0.0.1:8181',original+';'+host))
    def test_invalid_proxy_or_destination(self):
        for url,proxy in [('https://other.example',''),('http://briefing-news.unit.ts.net',''),
                          ('https://briefing-news.unit.ts.net/a',''),('https://briefing-news.unit.ts.net','localhost:70001'),
                          ('https://briefing-news.unit.ts.net','other.example:8888')]:
            with self.assertRaises(Invalid):window.arguments(Path('test'),url,proxy,'')
        with self.assertRaises(Invalid):
            window.arguments(Path('test'),'https://briefing-news.unit.ts.net','127.0.0.1:8888','ok\nother')

class LocalRecovery(unittest.TestCase):
    def test_offline_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);key=root/'private'/'example.dpapi';pub=key.with_suffix('.pub')
            with patch.dict(os.environ,{'BRIEF_DATA':str(root/'data')}):
                with closing(connect()) as c:
                    init(c);import_sources(c,ROOT/'sources.opml')
                backups.keygen(key,pub)
                dest=root/'archives'
                name=backups.backup(pub,dest)['file'];src=dest/name
            result,out=restore_copy.check(src,key=key)
            self.assertIsNone(out)
            self.assertEqual(result['counts']['sources'],19)
            self.assertIn('信源 19',restore_copy.summary(result))
            self.assertEqual(set(key.parent.iterdir()),{key,pub})
            with self.assertRaises(Invalid):restore_copy.check(src,key.parent,key)
            with self.assertRaises(Invalid):restore_copy.check(src,dest,key)
            parent=root/'isolated';parent.mkdir()
            copied,folder=restore_copy.check(src,parent,key)
            db=folder/'briefing.sqlite'
            self.assertTrue(db.is_file())
            digest=backups.hashfile(db)
            with self.assertRaises(Invalid):restore_copy.check(src,parent,key)
            self.assertEqual(digest,backups.hashfile(db))
            self.assertEqual(copied['sha256'],result['sha256'])
            blob=src.read_bytes()
            src.write_bytes(blob[:-1]+bytes([blob[-1]^1]))
            with self.assertRaises(Invalid):restore_copy.check(src,key=key)
if __name__=='__main__':unittest.main()
