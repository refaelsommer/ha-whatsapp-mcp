import hashlib
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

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
        downloaded = Mock()
        self.controller.commit.side_effect = lambda job: downloaded.assert_called_once_with(job)
        stage_and_commit(self.source, self.controller, self.args, downloaded=downloaded)
        calls = self.controller.upload.call_args_list
        self.assertEqual([c.args[1] for c in calls], [0, CHUNK])
        self.assertEqual(b''.join(c.args[2] for c in calls), self.data)
        self.controller.commit.assert_called_once_with('j')
        self.source.delete_and_verify.assert_not_called()

    def test_changed_source_never_commits(self):
        self.source.open.return_value = io.BytesIO(b'z' * len(self.data))
        downloaded = Mock()
        with self.assertRaises(ValueError):
            stage_and_commit(self.source, self.controller, self.args, downloaded=downloaded)
        downloaded.assert_not_called()
        self.controller.commit.assert_not_called()

    def test_uncertain_job_never_replays_or_deletes(self):
        result = dict(job='j', state='unknown_outcome')
        self.controller.begin.return_value = self.controller.status.return_value = result
        self.assertEqual(stage_and_commit(self.source, self.controller, self.args), result)
        self.source.open.assert_not_called()
        self.assertEqual(finish_cleanup(self.source,self.controller,'j')['drive_cleanup'], 'awaiting_receipt')
        self.source.delete_and_verify.assert_not_called()

    def test_cleanup_failure_preserves_receipt(self):
        self.controller.status.return_value = dict(state='succeeded', receipt='msg1')
        self.source.delete_and_verify.side_effect = OSError()
        result = finish_cleanup(self.source,self.controller,'j')
        self.assertEqual((result['receipt'],result['drive_cleanup']), ('msg1','unconfirmed'))
        self.controller.commit.assert_not_called()
