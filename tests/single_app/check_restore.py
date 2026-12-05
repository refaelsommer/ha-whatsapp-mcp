from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from session_restore import stage_session


class SessionRestore(unittest.TestCase):
    def test_restore_and_rejections(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'backup.db'
            with closing(sqlite3.connect(source)) as db, db:
                db.execute('CREATE TABLE whatsmeow_device(jid TEXT PRIMARY KEY)')
                db.execute("INSERT INTO whatsmeow_device VALUES ('synthetic-device')")
            original = source.read_bytes()
            digest = hashlib.sha256(original).hexdigest()
            def stage(ref='person-a', sha=digest, device='synthetic-device'):
                return stage_session(source, root / 'stage', ref, sha, device)
            dest = stage()
            self.assertEqual(dest.read_bytes(), original)
            self.assertEqual(dest.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                stage()
            for sha, device in [(digest, 'wrong-device'), ('0' * 64, 'synthetic-device')]:
                with self.assertRaises(ValueError):
                    stage('person-b', sha, device)
            Path(str(source) + '-wal').touch()
            with self.assertRaises(ValueError):
                stage('person-b')
            self.assertFalse(any((root / 'stage/person-b').iterdir()))
            self.assertEqual(source.read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
