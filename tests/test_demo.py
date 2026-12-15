"""A clean checkout should let a reader try an editorial decision offline."""
from contextlib import closing
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from briefing.core import Invalid, connect, data_dir
from demo import preview
from studio.paths import folders


class Demo(unittest.TestCase):
    def test_fresh_checkout_does_not_inherit_another_desks_directories(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, clear=True):
            root = Path(tmp).resolve() / 'folder' / 'checkout'
            root.mkdir(parents=True)
            self.assertEqual(folders(root), (root / '.local' / 'private', root / '.local' / 'outputs'))
            (root / '.use-work-layout').touch()
            self.assertEqual(folders(root), (root.parents[1] / 'work' / 'private', root.parent))
            os.environ['BRIEF_PRIVATE_HOME'] = str(root / 'own')
            self.assertEqual(folders(root)[0], root / 'own')

    def test_synthetic_data_and_native_form(self):
        with tempfile.TemporaryDirectory() as real, patch.dict(os.environ, {
                'BRIEF_DATA': real, 'BRIEF_ALLOW_API': 'explicit', 'BRIEF_PRODUCTION': '0', 'INVOCATION_ID': ''}):
            with patch('socket.getaddrinfo', side_effect=AssertionError('offline demo')), preview() as app:
                self.assertEqual(os.environ['BRIEF_ALLOW_API'], 'off')
                folder = data_dir()
                self.assertNotEqual(folder, Path(real).resolve())
                with closing(connect()) as db:
                    self.assertEqual(db.execute('SELECT count(*) FROM items').fetchone()[0], 5)
                    categories = [row[0] for row in db.execute('SELECT category FROM events')]
                    self.assertCountEqual(categories, ['guide', 'release', 'forecast', 'review'])
                base = 'http://127.0.0.1:8768'
                c = app.test_client()
                page = c.get('/', base_url=base)
                self.assertIn('本机演示', page.text)
                self.assertIn('2 条来源', page.text)
                self.assertEqual(page.headers['Referrer-Policy'], 'same-origin')
                csrf = c.get('/api/session', base_url=base).json['csrf']
                headers = {'Origin': base, 'Sec-Fetch-Site': 'same-origin'}
                for path in ['/api/claim', '/source/0/add', '/event/1/analyze', '/settings/resume']:
                    result = c.post(path, base_url=base, data={'_csrf': csrf}, headers=headers)
                    self.assertEqual(result.status_code, 409 if path.startswith('/api/') else 400)
                    self.assertIn('未连接外部服务', result.json['error'] if result.is_json else result.text)
                result = c.post('/event/2/topic', base_url=base, data={'_csrf': csrf}, headers=headers)
                self.assertEqual((result.status_code, result.location), (303, '/draft/1'))
                self.assertIn('已加入今日稿', c.get('/draft/1', base_url=base).text)
            self.assertFalse(folder.exists())
            self.assertEqual(list(Path(real).iterdir()), [])
            self.assertEqual(os.environ['BRIEF_DATA'], real)
            self.assertEqual(os.environ['BRIEF_ALLOW_API'], 'explicit')

    def test_no_production_preview(self):
        with patch.dict(os.environ, {'BRIEF_PRODUCTION': '1'}), self.assertRaises(Invalid), preview():
            self.fail('unexpected preview on server')
