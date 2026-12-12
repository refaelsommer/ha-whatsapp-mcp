"""Observe a fetch in flight through the combined HA app's coordinator."""
import hashlib
import io
from pathlib import Path
import sys
import sqlite3
import threading
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "whatsapp_mcp"))
from drive_delivery import CHUNK
from media_drive import DriveJobs


class FetchProgressTests(unittest.TestCase):
    def test_fetch_launch_failure_retains_the_existing_upload_for_retry(self):
        controller = Mock()
        controller.begin.return_value = {'job': 'fixture', 'state': 'receiving'}
        controller.status.return_value = {'state': 'receiving'}
        data = b'fixture'
        args = {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'drive.json').write_text('{"folder_id":"fixture"}')
            jobs = DriveJobs(root, controller)
            self.addCleanup(jobs.db.close)
            self.addCleanup(jobs.close)
            with patch('media_drive.begin_upload', return_value=(None, 'file', 'session')) as begin, patch(
                    'media_drive.StagedFile') as source:
                initial = jobs.begin(args)
                with patch.object(threading.Thread, 'start', side_effect=RuntimeError('unavailable')):
                    with self.assertRaises(RuntimeError):
                        jobs.commit(initial['job'])
                self.assertEqual(jobs.status(initial['job'])['drive_state'], 'awaiting_upload')
                self.assertEqual(jobs.begin(args), initial)
                source.return_value.open.assert_not_called()
                controller.commit.assert_not_called()
                begin.assert_called_once()

                threads = []
                real_thread = threading.Thread
                def capture_thread(**kwargs):
                    thread = real_thread(**kwargs)
                    threads.append(thread)
                    return thread
                with patch('media_drive.threading.Thread', side_effect=capture_thread), patch.object(
                        jobs, '_state', side_effect=sqlite3.OperationalError('busy')), patch.object(jobs, '_fetch') as fetch:
                    with self.assertRaises(sqlite3.OperationalError):
                        jobs.commit(initial['job'])
                    threads.pop().join(2)
                    fetch.assert_not_called()
                self.assertEqual(jobs.begin(args), initial)

                finished = threading.Event()
                def fetch(job, arguments, staged):
                    threads.append(threading.current_thread())
                    finished.set()
                with patch.object(jobs, '_fetch', side_effect=fetch) as fetched:
                    jobs.commit(initial['job'])
                    self.assertTrue(finished.wait(2))
                    threads[0].join(2)
                    jobs.commit(initial['job'])
                    fetched.assert_called_once_with(initial['job'], args, source.return_value)

    def test_status_while_second_chunk_is_in_flight(self):
        data = b"a" * (2 * CHUNK)
        digest = hashlib.sha256(data).hexdigest()
        second_chunk = threading.Event()
        resume = threading.Event()
        worker_threads = []
        controller = Mock()
        controller.begin.return_value = {"job": "example", "state": "receiving"}
        controller.status.return_value = {"state": "receiving"}

        def accept_chunk(job, offset, chunk, chunk_hash):
            if offset == CHUNK:
                worker_threads.append(threading.current_thread())
                second_chunk.set()
                if not resume.wait(5):
                    raise TimeoutError("test did not release second chunk")

        controller.upload.side_effect = accept_chunk
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "drive.json").write_text('{"folder_id":"example"}')
            jobs = DriveJobs(root, controller)
            try:
                with patch("media_drive.begin_upload", return_value=(None, "file", "session")), \
                     patch("media_drive.StagedFile") as source:
                    source.return_value.size = len(data)
                    source.return_value.digest = digest
                    source.return_value.open.return_value = io.BytesIO(data)
                    job = jobs.begin({"size": len(data), "sha256": digest})["job"]
                    jobs.commit(job)
                    try:
                        self.assertTrue(second_chunk.wait(5))
                        status = jobs.status(job)
                        self.assertEqual((status["ha_fetch_bytes"], status["ha_fetch_percent"]), (CHUNK, 50))
                    finally:
                        resume.set()
                    worker_threads[0].join(5)
                    self.assertFalse(worker_threads[0].is_alive())
                    self.assertEqual(jobs.status(job)["ha_fetch_percent"], 100)
                    sample = jobs.status(job)["ha_fetch_sample"]
                    self.assertEqual((sample["received_bytes"],sample["percent"]),(CHUNK,50))
                    self.assertGreater(sample["observed_unix"],0)
                    self.assertEqual(sample,status["ha_fetch_sample"])
                    controller.commit.assert_called_once_with(job)
            finally:
                resume.set()
                jobs.close()
                for worker in worker_threads:
                    worker.join(5)
                jobs.db.close()
