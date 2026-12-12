from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
sys.path.append(str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp_refael'))
from alias_restore import prepare_aliases, stage_aliases
from session_restore import prepare_worker, stage_session
from unittest.mock import patch
from register_restore import register
from accounts import Accounts
from media_restore import stage as stage_media
from profile_import import import_profile
from policy_restore import rebind_policy


class SessionRestore(unittest.TestCase):
    def test_session_snapshot_includes_committed_wal(self):
        from session_snapshot import snapshot_session
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source.db'
            with closing(sqlite3.connect(source)) as db:
                db.execute('PRAGMA journal_mode=WAL')
                db.execute('PRAGMA wal_autocheckpoint=0')
                for table in ('chats','messages','receipts','poll_votes'):
                    db.execute(f'CREATE TABLE {table}(id)')
                db.execute('CREATE TABLE whatsmeow_device(jid)')
                db.execute("INSERT INTO whatsmeow_device VALUES ('fixture')")
                db.execute("INSERT INTO messages VALUES (123)")
                db.commit()
                self.assertGreater(Path(str(source) + '-wal').stat().st_size, 0)
                digest = snapshot_session(source, root / 'staging', 'person-a', 'fixture')
            restored = root / 'staging/person-a/whatsapp.db'
            self.assertEqual(hashlib.sha256(restored.read_bytes()).hexdigest(), digest)
            with closing(sqlite3.connect(restored)) as db:
                self.assertEqual(db.execute('SELECT id FROM messages').fetchall(), [(123,)])

    def test_stage_account_cli_publishes_only_a_complete_reviewed_set(self):
        import json
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'legacy'
            store = source / 'store'
            store.mkdir(parents=True)
            (source / 'options.json').write_text(json.dumps({
                'cloud_endpoint_policy': json.dumps({'account': 'person-a'})}))
            with closing(sqlite3.connect(store / 'whatsapp.db')) as db, db:
                for table in ('chats', 'messages', 'receipts', 'poll_votes'):
                    db.execute(f'CREATE TABLE {table}(id)')
                db.execute('CREATE TABLE whatsmeow_device(jid)')
                db.execute("INSERT INTO whatsmeow_device VALUES ('fixture')")
            aliases = source / 'slack-watch-chats.json'
            raw = b'{"AUTO_FIXTURE":"123@g.us"}'
            aliases.write_bytes(raw)
            staging = root / 'staging'
            cmd = [sys.executable, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp/stage_account.py'),
                   'person-a', str(source), str(staging)]

            wrong_device = subprocess.run(cmd, input='other', capture_output=True, text=True, timeout=10)
            self.assertNotEqual(wrong_device.returncode, 0)
            self.assertEqual(list(staging.iterdir()), [])
            staged = subprocess.run(cmd, input='fixture', capture_output=True, text=True, timeout=10, check=True)
            target = staging / 'person-a'
            expected = dict(reference='person-a', aliases_sha256=hashlib.sha256(raw).hexdigest(),
                            session_sha256=hashlib.sha256((target / 'whatsapp.db').read_bytes()).hexdigest())
            self.assertEqual(json.loads(staged.stdout), expected)
            self.assertEqual((target / aliases.name).read_bytes(), raw)
            repeated = subprocess.run(cmd, input='fixture', capture_output=True, text=True, timeout=10)
            self.assertNotEqual(repeated.returncode, 0)
            self.assertEqual(list(staging.iterdir()), [target])

    def test_media_ledger_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'ledger').mkdir()
            media = root / 'ledger/media.sqlite3'
            drive = root / 'drive-jobs.sqlite'
            with closing(sqlite3.connect(media)) as db, db:
                db.execute('CREATE TABLE transfers(job, account, state, receipt)')
                db.execute("INSERT INTO transfers VALUES ('job1','person-a','succeeded','receipt1')")
            with closing(sqlite3.connect(drive)) as db, db:
                db.execute('CREATE TABLE jobs(job, state, session)')
                db.execute("INSERT INTO jobs VALUES ('job1','reconcile',NULL)")
            def restore(ref):
                return stage_media(root / 'staging', root, ref, dict(reference=ref,
                    media_sha256=hashlib.sha256(media.read_bytes()).hexdigest(),
                    drive_sha256=hashlib.sha256(drive.read_bytes()).hexdigest()))
            with self.assertRaises(ValueError):
                restore('person-a')
            with closing(sqlite3.connect(drive)) as db, db:
                db.execute("UPDATE jobs SET state='deleted'")
            with self.assertRaises(ValueError):
                restore('person-b')
            dest = restore('person-a')
            for path in (media, drive):
                self.assertEqual((dest / path.relative_to(root)).read_bytes(), path.read_bytes())
            with self.assertRaises(ValueError):
                restore('person-a')

    def test_register_prepared_slots(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'options.json').write_text('{"reserve_existing_accounts":true}')
            registry = Accounts(root / 'registry', reserve_legacy=True)
            for ref in ('person-a', 'person-b'):
                manifest = {'reference': ref}
                for key, path in [('session_sha256', root / 'workers' / ref / 'whatsapp.db'),
                                  ('aliases_sha256', root / 'account-config' / ref / 'slack-watch-chats.json')]:
                    path.parent.mkdir(parents=True)
                    path.write_bytes((ref + key).encode())
                    path.chmod(0o600)
                    manifest[key] = hashlib.sha256(path.read_bytes()).hexdigest()
                import os
                # Local fixtures use the test runner's UID.
                with patch('register_restore.worker_uid', return_value=os.getuid()):
                    with self.assertRaises(ValueError):
                        register(root, ref, ref, dict(manifest, aliases_sha256='0'*64))
                    self.assertIsNone(registry.generation(ref))
                    register(root, ref, ref, manifest)
                    register(root, ref, ref, manifest)
                    with self.assertRaises(ValueError):
                        register(root, ref, 'other', manifest)
            self.assertEqual(registry.list(), [('person-a','person-a'), ('person-b','person-b')])

    def test_legacy_profile_import(self):
        old, new, catalog = 'a'*40, 'b'*40, 'c'*64
        policy = '{"account":"person-a","backend_revision":"%s","catalog_sha256":"%s","grants":[]}' % (old, catalog)
        evidence = dict(backup_sha256=hashlib.sha256(policy.encode()).hexdigest(),
                        previous_revision=old, replacement_revision=new, replacement_catalog=catalog)
        options = dict(cloud_endpoint_policy=policy, cloud_endpoint_enabled=True, cloud_endpoint_token='a'*48, allow_send=True,
                       allowed_recipients='+31 (600) 000-001,0031600000002,123@g.us',
                       cloud_read_identity=True, cloud_write_preflight=True)
        profile = import_profile(options, 'person-a', **evidence)
        self.assertEqual(profile['send_recipients'],
                         ['31600000001@s.whatsapp.net','31600000002@s.whatsapp.net','123@g.us'])
        self.assertTrue(profile['cloud_write_preflight'])
        self.assertEqual(profile['policy'], policy.replace(old, new))
        with self.assertRaises(ValueError):
            import_profile(dict(options, cloud_endpoint_policy=policy.replace('[]', '[{"tool":"send_message"}]')),
                           'person-a', **evidence)
        with self.assertRaises(ValueError):
            import_profile(options, 'person-b', **evidence)
        with self.assertRaises(ValueError):
            import_profile(dict(options, allowed_recipients='0600000001'), 'person-a', **evidence)

    def test_live_and_staged_aliases_reject_the_same_ambiguous_mapping(self):
        from watch_registry import WatchRegistry, parse_watches
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'aliases.json'
            for raw, manual in [
                    (b'{"FIRST":"1@g.us","FIRST":"2@g.us"}', {}),
                    (b'{"FIRST":"1@g.us"}', {'FIRST': '2@g.us', 'RENAMED': '1@g.us'})]:
                source.write_bytes(raw)
                manifest = dict(reference='person-a', watches=manual, sha256=hashlib.sha256(raw).hexdigest())
                with self.subTest(raw=raw):
                    with self.assertRaises(ValueError):
                        stage_aliases(source, root / 'staging', 'person-a', manifest)
                    with self.assertRaises(ValueError):
                        WatchRegistry(manual, source)
                    self.assertEqual(source.read_bytes(), raw)
            with self.assertRaises(ValueError):
                parse_watches('', '{"GROUP":"1@g.us","GROUP":"2@g.us"}')
            source.write_bytes(b'{"FIRST":"1@g.us"}')
            manual = {'RENAMED': '1@g.us'}
            registry = WatchRegistry(manual, source)
            self.assertEqual(registry.register('1@g.us'), 'RENAMED')
            alias = registry.register('2@g.us')
            manifest = dict(reference='person-a', watches=manual, sha256=hashlib.sha256(source.read_bytes()).hexdigest())
            staged = stage_aliases(source, root / 'staging', 'person-a', manifest)
            self.assertEqual(staged.read_bytes(), source.read_bytes())
            self.assertEqual(WatchRegistry(manual, staged).register('2@g.us'), alias)

    def test_alias_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'backup.json'
            source.write_bytes(b'{"AUTO_FIXTURE":"123@g.us"}')
            manifest = dict(reference='person-a', sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                            watches={'FIXED': '123@g.us'})
            def stage(ref, **changes):
                return stage_aliases(source, root / 'stage', ref, {**manifest, **changes})
            for changes in [dict(sha256=''), dict(watches={'AUTO_FIXTURE': '124@g.us'})]:
                with self.assertRaises(ValueError):
                    stage('person-a', **changes)
            with self.assertRaises(ValueError):
                stage('person-b')
            dest = stage('person-a')
            self.assertEqual(dest.read_bytes(), source.read_bytes())
            self.assertEqual(dest.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                stage('person-a')

            (root / 'stage').rename(root / 'session-staging')
            (root / 'options.json').write_text('{"reserve_existing_accounts":true}')
            with patch('alias_restore.os.chown') as owner:
                installed = prepare_aliases(root, 'person-a', manifest)
                self.assertEqual(owner.call_args.args[1:], (63000, 63000))
                self.assertEqual(installed.read_bytes(), source.read_bytes())
                with self.assertRaises(FileExistsError):
                    prepare_aliases(root, 'person-a', manifest)
                with self.assertRaises(ValueError):
                    prepare_aliases(root, 'person-b', manifest)
                self.assertFalse((root / 'account-config/person-b').exists())

    def test_rebind_preserves_grant_bytes(self):
        old, new, catalog = 'a' * 40, 'b' * 40, 'c' * 64
        raw = ('{"account":"person-a", "backend_revision": "' + old +
               '", "catalog_sha256":"' + catalog +
               '","grants":[{"arguments":{"limit":[1.000000000000000001]}}]}').encode()
        digest = hashlib.sha256(raw).hexdigest()
        self.assertEqual(rebind_policy(raw, 'person-a', digest, old, new, catalog),
                         raw.replace(old.encode(), new.encode()))
        for ref, sha, rev, cat in [('person-b', digest, old, catalog),
                                    ('person-a', '0'*64, old, catalog),
                                    ('person-a', digest, new, catalog),
                                    ('person-a', digest, old, '0'*64)]:
            with self.assertRaises(ValueError):
                rebind_policy(raw, ref, sha, rev, new, cat)

    def test_restore_and_rejections(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'backup.db'
            with closing(sqlite3.connect(source)) as db, db:
                db.execute('CREATE TABLE whatsmeow_device(jid TEXT PRIMARY KEY)')
                db.execute("INSERT INTO whatsmeow_device VALUES ('synthetic-device')")
            incomplete_digest = hashlib.sha256(source.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, 'archive tables'):
                stage_session(source, root / 'stage', 'person-a', incomplete_digest, 'synthetic-device')
            self.assertFalse(any((root / 'stage/person-a').iterdir()))
            with closing(sqlite3.connect(source)) as db, db:
                db.execute('CREATE TABLE chats(jid TEXT)')
                db.execute('CREATE TABLE messages(message_id TEXT)')
                db.execute('CREATE TABLE receipts(message_id TEXT)')
                db.execute('CREATE TABLE poll_votes(poll_id TEXT)')
                db.execute("INSERT INTO messages VALUES ('fixture-message')")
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
            (root / 'workers').mkdir()
            (root / 'options.json').write_text('{"reserve_existing_accounts":true}')
            (root / 'stage').rename(root / 'session-staging')
            with patch('session_restore.os.chown') as owner:
                prepared = prepare_worker(root, 'person-a', digest, 'synthetic-device')
                owner.assert_called_once_with(prepared, 63000, 63000)
                self.assertEqual(prepared.read_bytes(), original)
                with self.assertRaises(FileExistsError):
                    prepare_worker(root, 'person-a', digest, 'synthetic-device')
            (root / 'session-staging').rename(root / 'stage')
            Path(str(source) + '-wal').touch()
            with self.assertRaises(ValueError):
                stage('person-b')
            self.assertFalse(any((root / 'stage/person-b').iterdir()))
            self.assertEqual(source.read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
