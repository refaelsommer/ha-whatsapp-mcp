import hashlib
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'whatsapp_mcp_gateway'))
from drive_delivery import CHUNK, stage_and_commit, finish_cleanup


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.data = b'p' * (CHUNK + 19)
        self.source = Mock(size=len(self.data), digest=hashlib.sha256(self.data).hexdigest())
        self.args = dict(size=len(self.data), sha256=self.source.digest)
        self.source.open.return_value = io.BytesIO(self.data)
        self.controller = Mock()
        self.controller.begin.return_value = dict(job='j', state='receiving')

    def test_chunks_and_commit(self):
        observed = []
        stage_and_commit(self.source, self.controller, self.args, on_fetch=observed.append)
        self.assertEqual(observed, [CHUNK, len(self.data)])
        calls = self.controller.upload.call_args_list
        self.assertEqual([c.args[1] for c in calls], [0, CHUNK])
        self.assertEqual(b''.join(c.args[2] for c in calls), self.data)
        self.controller.commit.assert_called_once_with('j')
        self.source.delete.assert_not_called()

    def test_drive_commit_after_ledger_interruption_skips_google_fetch(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'candidates'))
        from media_drive import DriveJobs
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'drive.json').write_text('{"folder_id":"fixture"}')
            jobs = DriveJobs(root, self.controller)
            try:
                with jobs.db:
                    jobs.db.execute('INSERT INTO jobs VALUES (?,?,?,?,?)',
                                    ('j', '{"size":10,"sha256":"test"}', 'id', 'session', 'awaiting_upload'))
                self.controller.status.return_value = {'state':'interrupted'}
                with patch('media_drive.StagedFile') as staged:
                    for _ in range(2):
                        result = jobs.commit('j')
                        self.assertEqual(result['drive_state'], 'reconcile')
                        self.assertIsNone(result['receipt'])
                    staged.return_value.validate.assert_not_called()
                    staged.return_value.open.assert_not_called()
                    staged.return_value.delete.assert_not_called()
                self.controller.commit.assert_not_called()
            finally:
                jobs.close()
                jobs.db.close()

    def test_cancel_fences_commit_before_drive_cleanup_and_resumes_on_retry(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'candidates'))
        from media_drive import DriveJobs
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'drive.json').write_text('{"folder_id":"fixture"}')
            jobs = DriveJobs(root,self.controller)
            try:
                with jobs.db:
                    jobs.db.execute('INSERT INTO jobs VALUES (?,?,?,?,?)',
                                    ('j','{"size":12,"sha256":"test"}', 'id','session','awaiting_upload'))
                self.controller.status.return_value = {'state':'receiving'}
                self.controller.cancel.return_value = {'state':'cancelled'}
                with patch('media_drive.StagedFile') as staged:
                    staged.return_value.discard_upload.side_effect = [OSError(),None]
                    with self.assertRaises(OSError):
                        jobs.cancel('j')
                    self.controller.status.return_value = {'state':'cancelled'}
                    self.assertEqual(jobs.commit('j')['drive_state'],'cancel_cleanup')
                    self.assertEqual(jobs.cancel('j')['drive_state'],'cancelled_deleted')
                    self.assertEqual(jobs.cancel('j')['drive_state'],'cancelled_deleted')
                    staged.return_value.close_upload.assert_called_once_with('session')
                    self.controller.commit.assert_not_called()
            finally:
                jobs.close()
                jobs.db.close()

    def test_begin_retry_only_returns_upload_session_while_receiving(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'candidates'))
        from media_drive import DriveJobs
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'drive.json').write_text('{"folder_id":"fixture"}')
            jobs = DriveJobs(root, self.controller)
            try:
                with patch('media_drive.begin_upload', return_value=(None, 'id', 'session')) as create:
                    first = jobs.begin(self.args)
                    self.assertEqual(first, jobs.begin(self.args))
                    self.assertEqual(first['upload_url'], 'session')
                    self.controller.begin.return_value['state'] = 'interrupted'
                    retry = jobs.begin(self.args)
                    self.assertEqual(retry, {'job':'j','state':'reconcile','media_state':'interrupted'})
                    self.assertIsNone(jobs.db.execute('SELECT session FROM jobs').fetchone()[0])
                    self.controller.begin.return_value['job'] = 'missing-drive-row'
                    self.assertNotIn('upload_url', jobs.begin(self.args))
                    create.assert_called_once()
            finally:
                jobs.close()
                jobs.db.close()

    def test_review_cleanup_waits_for_verified_receipt(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'candidates'))
        from media_drive import DriveJobs
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'drive.json').write_text('{"folder_id":"fixture"}')
            jobs = DriveJobs(root, self.controller)
            jobs.stop.set()
            jobs.reaper.join()
            try:
                with jobs.db:
                    jobs.db.execute('INSERT INTO jobs VALUES (?,?,?,?,?)',
                                    ('j','{"size":10,"sha256":"test"}','id',None,'review_required'))
                with patch('media_drive.StagedFile') as staged:
                    for media in ({'state':'interrupted'}, {'state':'succeeded','receipt':None}):
                        self.controller.status.return_value = media
                        jobs._reconcile_once(True)
                        staged.return_value.delete.assert_not_called()
                    self.controller.status.return_value = {'state':'succeeded','receipt':'confirmed1'}
                    jobs._reconcile_once(False)
                    staged.return_value.delete.assert_not_called()
                    jobs._reconcile_once(True)
                    jobs._reconcile_once(True)
                    staged.return_value.delete.assert_called_once()
                    self.assertEqual(jobs.status('j')['drive_state'], 'deleted')
                    self.controller.commit.assert_not_called()
            finally:
                jobs.db.close()

    def test_cleanup_check_resumes_after_confirmed_delete(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "candidates"))
        from media_drive import DriveJobs
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'drive.json').write_text('{"folder_id":"fixture"}')
            jobs = DriveJobs(root,self.controller)
            jobs.stop.set()
            jobs.reaper.join()
            with jobs.db:
                jobs.db.execute('INSERT INTO jobs VALUES (?,?,?,?,?)',
                                ('j','{"size":10,"sha256":"test"}','id',None,'reconcile'))
            self.controller.status.return_value = dict(state='succeeded',receipt='confirmed1')
            with patch('media_drive.StagedFile') as staged:
                staged.return_value.verify_deleted.side_effect = [OSError(),None]
                jobs._reconcile_once(False)
                self.assertEqual(jobs.status('j')['drive_state'],'verifying_deletion')
                jobs.db.close()
                jobs = DriveJobs(root,self.controller)
                jobs.stop.set()
                jobs.reaper.join()
                jobs._reconcile_once(False)
                self.assertEqual(jobs.status('j')['drive_state'],'deleted')
                staged.return_value.delete.assert_called_once()
                self.assertEqual(staged.return_value.verify_deleted.call_count,2)
                self.controller.commit.assert_not_called()
            jobs.db.close()

    def test_changed_source_never_commits(self):
        self.source.open.return_value = io.BytesIO(b'z' * len(self.data))
        observed = []
        with self.assertRaises(ValueError):
            stage_and_commit(self.source, self.controller, self.args, on_fetch=observed.append)
        self.assertNotIn(len(self.data), observed)
        self.controller.commit.assert_not_called()

    def test_uncertain_job_never_replays_or_deletes(self):
        result = dict(job='j', state='unknown_outcome')
        self.controller.begin.return_value = self.controller.status.return_value = result
        self.assertEqual(stage_and_commit(self.source, self.controller, self.args), result)
        self.source.open.assert_not_called()
        self.assertEqual(finish_cleanup(self.source,self.controller,'j')['drive_cleanup'], 'awaiting_receipt')
        self.source.delete.assert_not_called()

    def test_cleanup_failure_preserves_receipt(self):
        self.controller.status.return_value = dict(state='succeeded', receipt='msg1')
        self.source.delete.side_effect = OSError()
        result = finish_cleanup(self.source,self.controller,'j')
        self.assertEqual((result['receipt'],result['drive_cleanup']), ('msg1','unconfirmed'))
        self.controller.commit.assert_not_called()

    def test_non_text_receipt_cannot_delete_staging_object(self):
        self.controller.status.return_value = dict(state='succeeded', receipt={'id': 'unconfirmed'})
        result = finish_cleanup(self.source, self.controller, 'j')
        self.assertEqual(result['drive_cleanup'], 'awaiting_receipt')
        self.source.delete.assert_not_called()

    def test_staging_rejects_incomplete_metadata_before_deletion(self):
        import json
        from drive_staging import StagedFile
        source = StagedFile('file', 'folder', len(self.data), self.source.digest, lambda: 'fixture')
        metadata = dict(parents=['folder'], trashed=False, ownedByMe=True,
                        size=str(source.size), sha256Checksum=source.digest)
        body = json.dumps(metadata).encode()
        for payload, declared_length in ((body.ljust(8192) + b'extra', 8197), (body, len(body) + 1)):
            with self.subTest(declared_length=declared_length):
                response = io.BytesIO(payload)
                response.length = declared_length
                source.opener = Mock()
                source.opener.open.side_effect = [response, AssertionError('Unexpected deletion')]
                with self.assertRaises(ValueError):
                    source.delete()
                self.assertTrue(response.closed)
                self.assertEqual(source.opener.open.call_count, 1)

    def test_new_session_can_be_cancelled_using_the_same_validated_location(self):
        from email.message import Message
        from unittest.mock import MagicMock
        from drive_staging import begin_upload
        location = 'https://www.googleapis.com/upload/drive/v3/files?upload_id=fixture'
        for url in (location, location.replace('/upload/drive/v3/files', '/drive/v3/files')):
            with self.subTest(url=url), patch('drive_staging.build_opener') as build:
                response = MagicMock()
                response.headers = Message()
                response.headers['Location'] = url
                response.__enter__.return_value = response
                cancelled = MagicMock()
                cancelled.__enter__.return_value.status = 204
                build.return_value.open.side_effect = [io.BytesIO(b'{"ids":["file"]}'), response, cancelled]
                args = ('folder', len(self.data), self.source.digest, lambda: 'fixture')
                if url != location:
                    with self.assertRaises(ValueError):
                        begin_upload(*args)
                    continue
                source, _, session = begin_upload(*args)
                source.close_upload(session)
                request = build.return_value.open.call_args.args[0]
                self.assertEqual((request.full_url, request.get_method()), (location, 'DELETE'))
