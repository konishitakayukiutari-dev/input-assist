import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from portable import export_portable, import_portable
from storage import save_encrypted, load_data, is_encrypted

class PortableTests(unittest.TestCase):
    def test_portable_and_local_save(self):
        data = [{'name': '大阪', 'sender': {'姓': '田中'}, 'patterns': []}]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'sample.iapack'
            with patch('storage._crypt', side_effect=AssertionError('DPAPI must not be used for distribution')):
                export_portable(path, data, 'テスト配布パスワード1234')
                result = import_portable(path, 'テスト配布パスワード1234')
            self.assertEqual(result, data)
            self.assertNotIn('田中'.encode(), path.read_bytes())
            local = Path(folder) / 'templates.json'
            save_encrypted(local, result)
            self.assertTrue(is_encrypted(local))
            self.assertEqual(load_data(local), data)
            original = local.read_bytes()
            with self.assertRaises(ValueError):
                import_portable(path, 'wrong password')
            self.assertEqual(local.read_bytes(), original)
            raw = path.read_bytes()
            export_portable(path, data, 'テスト配布パスワード1234')
            self.assertNotEqual(path.read_bytes(), raw)
            path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
            with self.assertRaises(ValueError):
                import_portable(path, 'テスト配布パスワード1234')

    def test_invalid_and_short_password(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'test.iapack'
            with self.assertRaises(ValueError):
                export_portable(path, [], 'short')
            self.assertFalse(path.exists())
            path.write_bytes(b'not a distribution file')
            with self.assertRaises(ValueError):
                import_portable(path, 'test password')
