"""Cross-language, offline voice test. Stub the account and ASR, use real Opus and reports."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from threading import Barrier, Timer
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'clients'), str(ROOT / 'whatsapp_mcp')]

import dot_voice_parallel as parallel
import dot_voice_worker as worker
from voice_audio import PreparedClip, WIDE_CHUNK_BYTES, _encode
from voice_pipeline import Failure
import voice_service as service

HOST = parallel._host
DURATIONS = (70, *range(1, 7), 71, *range(8, 20))
WIDTH = 8


def model_host(endpoints, folder, hashes, language):
    # Reaching the barrier proves the live controller admitted all eight lanes
    # before the first result. Distinct PCM lengths identify out-of-order replies.
    lanes = WIDTH - 1 if folder == 'overlap' else WIDTH
    gate = Barrier(lanes, timeout=15)

    def recognize(model, pcm, lang, metrics):
        samples = len(pcm) // 2
        if folder == 'pty-boundary':
            return 'קול ' + str(samples)
        index = DURATIONS.index(samples // worker.RATE)
        if index < lanes:
            gate.wait()
        if index == 1:
            raise Failure('no_speech')
        return 'קול ' + str(samples)

    with patch.object(worker, '_load_model', return_value=object()), \
            patch.object(worker, '_recognize', recognize):
        HOST(endpoints, folder, hashes, language)


def run_worker(mode):
    import dot_voice_bridge
    with patch.object(parallel, '_host', model_host), \
            parallel.ParallelSession(mode, {}, 'en', width=WIDTH) as session:
        if mode.startswith('pty'):
            from dot_voice_pty import serve
            ok = serve(session)
        else:
            ok = dot_voice_bridge.run(session) == (mode not in ('wrong-receipt', 'revoke'))
        if not ok:
            raise SystemExit(1)


class VoiceNDJSON(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clips = []
        start = 0
        for seconds in DURATIONS:
            pcm = b'\x00\x40' * (worker.RATE * seconds)
            cls.clips.append(PreparedClip(_encode(pcm), start, start + len(pcm)))
            start += len(pcm)

    def setUp(self):
        self.jobs = service.VoiceJobs()
        host = Mock()
        host.process.poll.return_value = None
        self.workers = SimpleNamespace(running={'a': host}, voice_jobs=self.jobs, storage=None)
        self.notify = Mock()
        self.access = Mock(return_value=None)
        self.calls = []
        self.enterContext(patch.object(service, 'account_is_current', return_value=True))
        self.enterContext(patch.object(service.legacy_permissions, 'blocked', return_value=False))
        self.enterContext(patch.object(service.archive_client, 'query', return_value='audio'))
        self.enterContext(patch('codex_sends.WorkerTextClient'))
        self.prepare = self.enterContext(patch('voice_audio.prepare', return_value=self.clips))

    def tearDown(self):
        with self.jobs.lock:
            for job in self.jobs.current.values():
                job['consumed'].set()

    def request(self, args):
        action, part = args['progress_action'], args['part']
        self.assertIn(action, ('read', 'verify', 'recognized', 'gap', 'translating'))
        self.calls.append((action, part))
        if action == 'read':
            self.assertEqual(args['window'], WIDTH)
            self.assertEqual(args['byte_limit'], WIDE_CHUNK_BYTES)
        else:
            self.assertNotIn('window', args)
        return service.transcribe_authorized(
            Mock(), self.workers, 'a', 'gen', '1@lid', 'source', 'auto', self.access,
            renew=lambda: time.time() + 240, notify=self.notify, event_ref='event',
            alias='test', all_access=lambda *_: True, part=part,
            byte_offset=args.get('byte_offset', 0), byte_limit=args.get('byte_limit', WIDE_CHUNK_BYTES),
            progress_action=action, part_digest=args.get('part_sha256'),
            failure_stage=args.get('failure_stage'), window=args.get('window', 1))

    def exercise(self, mode):
        # Bound failures across both languages, including a stuck child process.
        cmd = ['node', str(Path(__file__).with_suffix('.mjs')), sys.executable, __file__, mode]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              text=True, start_new_session=True) as proc:
            timer = Timer(120, os.killpg, (proc.pid, signal.SIGKILL))
            timer.start()
            try:
                for line in proc.stdout:
                    request = json.loads(line)
                    value = self.request(request['args'])
                    if mode == 'revoke' and value.get('state') == 'reported':
                        self.access.return_value = 'READ_NOT_GRANTED'
                    if mode.endswith('wrong-receipt') and value.get('state') == 'reported':
                        value['part_sha256'] = '0' * 64
                    proc.stdin.write(json.dumps(dict(id=request['id'], value=value)) + '\n')
                    proc.stdin.flush()
                self.assertEqual(proc.wait(), 0)
            finally:
                timer.cancel()
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGKILL)
        self.prepare.assert_called_once()
        if mode in ('success', 'overlap', 'pty', 'pty-boundary'):
            self.assertEqual(self.calls[-1], ('translating', 19))
            self.assertEqual(self.calls.count(('translating', 19)), 1)
            notice = self.notify.call_args_list[-1]
            self.assertEqual(notice.kwargs['stage'], 'translate')
            self.assertEqual(notice.kwargs['gaps'], int(mode != 'pty-boundary'))
        else:
            self.assertFalse(any(op == 'translating' for op, _ in self.calls))
        return [(action, part) for action, part in self.calls if action in ('recognized', 'gap')]

    def test_twenty_ordered_reports_and_silent_gap(self):
        reports = self.exercise('success')
        self.assertEqual(reports, [('gap' if i == 1 else 'recognized', i) for i in range(20)])
        self.assertEqual([i for action, i in self.calls if action == 'read'], [0, *range(8), 7, *range(8, 20)])
        for i in range(20):
            self.assertGreaterEqual(self.calls.count(('verify', i)), 2)
        self.assertFalse(self.jobs.current)
        self.assertEqual([c.args[0] for c in self.notify.call_args_list
                          if c.kwargs['stage'] == 'recognition'], [0, 5, *range(5, 100, 5)])

    def test_serialized_terminal_transport(self):
        self.assertEqual(len(self.exercise('pty')), 20)

    def test_terminal_45_minute_boundary(self):
        pcm = b'\x00\x40' * (worker.RATE * 135)
        encoded = _encode(pcm)
        self.prepare.return_value = [PreparedClip(encoded, i * len(pcm), (i+1) * len(pcm))
                                     for i in range(20)]
        self.assertEqual(self.exercise('pty-boundary'), [('recognized', i) for i in range(20)])
        self.assertEqual([i for action, i in self.calls if action == 'read'],
                         [i for i in range(20) for _ in range(3)])
        self.assertFalse(self.jobs.current)

    def test_terminal_cancellation_after_bad_receipt(self):
        self.assertEqual(self.exercise('pty-wrong-receipt'), [('recognized', 0)])

    def test_wide_continuation_during_slow_report(self):
        self.assertEqual(len(self.exercise('overlap')), 20)

    def test_revocation_stops_buffered_later_parts(self):
        self.assertEqual(self.exercise('revoke'), [('recognized', 0)])
        self.assertEqual(self.jobs.current['a']['next_part'], WIDTH)

    def test_wrong_receipt_cannot_advance_or_retry(self):
        self.assertEqual(self.exercise('wrong-receipt'), [('recognized', 0)])


if __name__ == '__main__':
    if sys.argv[1:2] == ['--worker']:
        run_worker(sys.argv[2])
    else:
        unittest.main()
