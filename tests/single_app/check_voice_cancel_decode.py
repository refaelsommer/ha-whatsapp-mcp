"""Exercise real stalled child processes without audio, model or network."""
import os
from pathlib import Path
import queue
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'clients'), str(ROOT/'whatsapp_mcp')]

import dot_voice_parallel as parallel
import dot_voice_worker as worker
from voice_audio import chunk
from voice_pipeline import Failure


def idle_host(*args):
    time.sleep(90)


DATA = b'OggSOpusHead' + bytes(90000)


def pages(index=0):
    page = dict(chunk(DATA, 0), part=index, parts=2, part_start_ms=index*1000,
                part_end_ms=(index+1)*1000, window=2)
    if index == 0:
        page['next_part'] = 1
    return [page]


class CancelDecode(unittest.TestCase):
    def setUp(self):
        self.entered = queue.Queue()
        self.children = []
        self.addCleanup(self.cleanup_children)
        real_popen = subprocess.Popen

        def launch(command, **kwargs):
            if command[0] != 'ffmpeg':
                return real_popen(command, **kwargs)
            self.assertEqual(kwargs['env'], {'PATH': os.environ['PATH']})
            self.assertEqual(command[command.index('-protocol_whitelist')+1], 'pipe')
            # Remain blocked even while the caller has outstanding input.
            child = real_popen([sys.executable, '-I', '-c', 'import time; time.sleep(90)'], **kwargs)
            self.children.append(child)
            communicate = child.communicate

            def blocked(*args, **options):
                self.entered.put(child)
                return communicate(*args, **options)
            child.communicate = blocked
            return child

        for change in (patch.object(subprocess, 'Popen', launch), patch.object(parallel, '_host', idle_host)):
            change.start()
            self.addCleanup(change.stop)

    def cleanup_children(self):
        for child in self.children:
            if child.poll() is None:
                child.kill()
            child.wait(2)

    def assert_reaped(self, *children):
        for child in children:
            self.assertIsNotNone(child.returncode)
            with self.assertRaises(ChildProcessError):
                os.waitpid(child.pid, os.WNOHANG)

    def test_serial_close_interrupts_io_without_inference_or_retry(self):
        with worker.Session('/fixture', {}) as session, patch.object(worker, '_infer') as infer:
            pending = session.submit(pages(), lease_expires=time.time()+120, authorize=lambda: True)
            child = self.entered.get(timeout=5)
            start = time.monotonic()
            session.close()
            self.assertLess(time.monotonic()-start, 3)
            self.assert_reaped(child)
            with self.assertRaisesRegex(Failure, 'closed'):
                pending.poll(3)
            self.assertEqual(len(self.children), 1)
            self.assertEqual(session.completed, 0)
            infer.assert_not_called()

    def test_parallel_cancel_reaps_all_lanes_without_affecting_other_session(self):
        with worker.Session('/fixture', {}) as other, parallel.ParallelSession('/fixture', {}, width=2) as session:
            pending = other.submit(pages(), lease_expires=time.time()+120, authorize=lambda: True)
            unrelated = self.entered.get(timeout=5)
            for index in range(2):
                session.submit(pages(index), lease_expires=time.time()+120, authorize=lambda: True)
            active = [self.entered.get(timeout=5) for _ in range(2)]
            start = time.monotonic()
            session.close()
            self.assertLess(time.monotonic()-start, 3)
            self.assert_reaped(*active)
            self.assertIsNone(session._child)
            self.assertIsNone(unrelated.poll())
            self.assertEqual(session.completed, 0)
            with self.assertRaisesRegex(Failure, 'closed'):
                session.poll(0)
            other.close()
            with self.assertRaisesRegex(Failure, 'closed'):
                pending.poll(3)

    def test_timeout_reaps_and_closed_registry_refuses_new_child(self):
        decoders = worker._Decoders()
        with patch.object(worker, 'DECODE_TIMEOUT', 0.2), self.assertRaisesRegex(Failure, 'decode_timeout'):
            worker._decode(DATA, time.monotonic()+60, decoders)
        self.assert_reaped(self.entered.get(timeout=1))
        decoders.close()
        with self.assertRaisesRegex(Failure, 'closed'):
            worker._decode(DATA, time.monotonic()+60, decoders)
        self.assertEqual(len(self.children), 1)

    def test_expiry_is_not_a_transient_timeout(self):
        decoders = worker._Decoders()
        with self.assertRaisesRegex(Failure, 'lease_deadline'):
            worker._decode(DATA, time.monotonic()+0.2, decoders)
        self.assert_reaped(self.entered.get(timeout=1))


if __name__ == '__main__':
    unittest.main()
