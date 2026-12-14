"""Synthetic transport and decoding only. No model or live service is called."""
from pathlib import Path
import subprocess
import sys
import time
from threading import Event
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'clients'), str(ROOT / 'whatsapp_mcp')]
import dot_voice_worker as worker
import voice_audio
import voice_pipeline as pipeline
from voice_service import VoiceJobs


def packets(clip, index, count):
    for offset in range(0, len(clip), voice_audio.CHUNK_BYTES):
        item = dict(voice_audio.chunk(clip, offset), part=index, parts=count)
        duration = 60000 if len(clip)==len(getattr(LocalWorker,'long_clip',b'')) else 58800
        item.update(part_start_ms=index*duration,part_end_ms=(index+1)*duration)
        if item['part_complete'] and index + 1 < count:
            item['next_part'] = index + 1
        yield item


def delayed_child(reader, writer, *args):
    # Exceed the old local poll budget and the normal capacity of an IPC pipe.
    seq, _, _ = reader.recv()
    time.sleep(60)
    writer.send((seq, None, 'fixture'*25000, None))
    reader.close()
    writer.close()


def synthetic_child(*args):
    # Real spawned worker and protocol. Count model loads inside that process.
    load = Mock(return_value=object())
    def recognize(model, pcm, language, metrics=None):
        assert model is load.return_value and pcm and language == 'en'
        if metrics is not None:
            from types import SimpleNamespace
            def segments():
                yield SimpleNamespace(text='private', temperature=0.0)
                time.sleep(0.025)  # Recognition must include consuming the iterator.
                yield SimpleNamespace(text='continuation', temperature=0.4)
                yield SimpleNamespace(text='final')
            return ' '.join(worker._segment_text(segments(), metrics))
        return str(load.call_count)
    with patch.object(worker, '_load_model', load), patch.object(worker, '_recognize', recognize):
        worker._child(*args)


def stale_child(reader, writer, *args):
    sequence, _, _ = reader.recv()
    writer.send((sequence - 1, None, 'stale', None))
    reader.close()
    writer.close()


class LocalWorker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clip = voice_audio._encode(b'\x00\x40' * (worker.RATE * 588 // 10))

    def setUp(self):
        self.session = worker.Session('/fixture', {})
        self.addCleanup(self.session.close)
        self.infer_patch = patch.object(worker, "_infer", return_value="synthetic")
        self.fake = self.infer_patch.start()
        self.addCleanup(self.infer_patch.stop)

    def test_exact_preflight_packet_contract(self):
        def read():
            args = {}
            while True:
                packet = voice_audio.sample(args)['structuredContent']
                yield packet
                if packet['part_complete']:
                    break
                args['byte_offset'] = packet['next_byte_offset']
        result = self.session.process(read(), authorize=lambda:True, lease_expires=time.time()+290)
        self.assertEqual(result.samples*2,voice_audio.CHECK_PCM_BYTES)
        self.assertEqual(result.part_sha256,voice_audio.CHECK_SHA256)

    def test_long_flow(self):
        for i in range(20):
            result = self.session.process(packets(self.clip, i, 20), authorize=lambda:True, lease_expires=time.time()+290)
            self.assertEqual(result.part, i)
            self.assertNotIn('synthetic', repr(result))
        self.assertEqual(self.session.samples, worker.RATE * 1176)
        self.assertEqual(self.fake.call_count, 20)
        self.assertIsNone(self.session.last_timing)

    def test_server_reports_follow_private_completion(self):
        jobs, identity = VoiceJobs(), object()
        def prepare(progress):
            return (self.clip,) * 20
        def read(index):
            offset = 0
            while True:
                packet = jobs.read('slot',identity,'event',prepare,part=index,
                                   staged=True,byte_offset=offset)
                packet.update(part_start_ms=index*58800,part_end_ms=(index+1)*58800)
                yield packet
                if packet['part_complete']:
                    return
                offset = packet['next_byte_offset']
        for index in range(20):
            result = self.session.process(read(index), authorize=lambda:True, lease_expires=time.time()+290)
            self.assertEqual(jobs.reports['slot','event'].completed,index)
            report = jobs.report('slot',identity,'event',index,result.part_sha256,'recognized')
            self.assertEqual(report,('recognition',5*(index+1),20,index+1,0))
        self.assertEqual(self.session.samples, worker.RATE * 1176)
        self.assertEqual(jobs.report('slot',identity,'event',19,result.part_sha256,'translating'),
                         ('translate',None,20,20,0))

    def test_stop_at_third(self):
        for i in range(2):
            self.session.process(packets(self.clip, i, 20), authorize=lambda:True, lease_expires=time.time()+290)
        self.fake.side_effect = RuntimeError('sensitive')
        with self.assertRaisesRegex(worker.Failure, '^recognition$'):
            self.session.process(packets(self.clip, 2, 20), authorize=lambda:True, lease_expires=time.time()+290)
        self.assertEqual(self.session.completed, 2)
        self.assertEqual(self.session.samples, worker.RATE * 1176 // 10)
        with self.assertRaisesRegex(worker.Failure, 'closed'):
            self.session.process(packets(self.clip, 2, 20), authorize=lambda:True, lease_expires=time.time()+290)

    def test_optional_large_page_limit(self):
        from base64 import b64encode
        from hashlib import sha256
        def page(size):
            data = bytes(size)
            digest = sha256(data).hexdigest()
            return dict(part=0, parts=1, byte_offset=0, byte_count=size, part_bytes=size,
                        part_start_ms=0, part_end_ms=1000, mime_type='audio/ogg',
                        part_sha256=digest, chunk_sha256=digest, part_complete=True,
                        audio_base64=b64encode(data).decode('ascii'))
        limit = 192 * 1024
        data, _ = worker._assemble([page(limit)], 0, 1)
        self.assertEqual(len(data), limit)
        with self.assertRaisesRegex(worker.Failure, 'chunk'):
            worker._assemble([page(limit + 1)], 0, 1)

    def test_bad_chunks(self):
        items = list(packets(self.clip, 0, 20))
        for modified in (items[:-1], items[::-1], items + items,
                         [dict(v, part_sha256='0'*64) for v in items],
                         [dict(v, chunk_sha256='0'*64) for v in items],
                         [dict(v, parts=True) for v in items]):
            with self.assertRaises(worker.Failure):
                worker.Session('/fixture', {}).process(modified, authorize=lambda:True, lease_expires=time.time()+290)
        self.fake.assert_not_called()

    def test_decode_timeout(self):
        with patch.object(subprocess, 'check_output', side_effect=subprocess.TimeoutExpired('ffmpeg', 30)) as decode, patch.object(pipeline,'sleep'):
            gap = self.session.process(packets(self.clip,0,20),authorize=lambda:True,lease_expires=time.time()+290)
            self.assertEqual(decode.call_count,3)
            self.assertEqual(gap.stage,'decode_timeout')
        self.assertEqual(self.session.completed, 0)
        self.fake.assert_not_called()

    def test_retries_reuse_exact_part_then_succeed(self):
        self.fake.side_effect = [worker.Failure('recognition_resource'),worker.Failure('recognition_resource'),'ok']
        with patch.object(pipeline,'sleep') as delay:
            result = self.session.process(packets(self.clip,0,20),authorize=lambda: True,lease_expires=time.time()+290)
        self.assertEqual([call.args[0] for call in delay.call_args_list],[0.25,0.5])
        self.assertEqual(len({id(c.args[0]) for c in self.fake.call_args_list}),1)
        self.assertEqual((self.fake.call_count,self.session.completed,result.text),(3,1,'ok'))

    def test_exhausted_recognition_preserves_later_parts(self):
        jobs, identity = VoiceJobs(), object()
        def read(i):
            offset = 0
            while True:
                packet = jobs.read('a',identity,'event',lambda _: (self.clip,)*4,
                                   part=i,byte_offset=offset,staged=True)
                packet.update(part_start_ms=i*58800,part_end_ms=(i+1)*58800)
                yield packet
                if packet['part_complete']:
                    break
                offset = packet['next_byte_offset']
        self.fake.side_effect = ['ok','ok'] + [worker.Failure('recognition_resource')]*3 + ['later']
        with patch.object(pipeline,'sleep'):
            for i in range(4):
                result = self.session.process(read(i),authorize=lambda:True,lease_expires=time.time()+290)
                gap = isinstance(result,worker.Gap)
                self.assertEqual(gap,i==2)
                report = jobs.report('a',identity,'event',i,result.part_sha256,'gap' if gap else 'recognized',
                                     failure_stage='recognition' if gap else None)
                self.assertEqual(report[1],[25,50,50,75][i])
        self.assertEqual(report[3:],(3,1))
        self.assertEqual(result.text,'later')
        self.assertEqual(self.session.gaps[0].part,2)
        self.assertEqual((self.session.gaps[0].start_ms,self.session.gaps[0].end_ms),(117600,176400))
        self.assertEqual(self.session.completed,3)

    def test_no_retry_after_revocation_or_format_failure(self):
        self.fake.side_effect = worker.Failure('recognition_resource')
        with patch.object(pipeline,'sleep'), self.assertRaisesRegex(worker.Failure,'authorization'):
            self.session.process(packets(self.clip,0,20),authorize=Mock(side_effect=[True,True,False]),
                                 lease_expires=time.time()+290)
        self.fake.assert_called_once()
        self.assertFalse(self.session.gaps)
        with patch.object(worker,'_decode',side_effect=worker.Failure('decode')) as decode, self.assertRaisesRegex(worker.Failure,'decode'):
            worker.Session('/fixture',{}).process(packets(self.clip,0,20),authorize=lambda:True,lease_expires=time.time()+290)
        decode.assert_called_once()

    def test_pending_across_yields(self):
        release = Event()
        self.addCleanup(release.set)
        self.fake.side_effect = lambda *_: release.wait(10) and 'success'
        job = self.session.submit(packets(self.clip,0,20), authorize=lambda:True, lease_expires=time.time()+290)
        for _ in range(10):
            self.assertIsNone(job.poll(0.01))
        self.assertEqual(self.session.completed,0)
        release.set()
        self.assertEqual(job.poll(5).text,'success')
        self.assertEqual(self.session.completed,1)
        self.fake.assert_called_once()

    def test_no_empty_or_late_completion(self):
        self.fake.return_value = ' '
        with self.assertRaisesRegex(worker.Failure,'no_speech'):
            self.session.process(packets(self.clip,0,20), authorize=lambda:True, lease_expires=time.time()+290)
        self.assertEqual(self.session.completed,0)
        with self.assertRaisesRegex(worker.Failure,'lease_deadline'):
            worker.Session('/fixture',{}).submit([],authorize=lambda:True, lease_expires=time.time()-1)
        session = worker.Session('/fixture',{})
        with patch.object(pipeline,'monotonic',return_value=0) as clock:
            def late(*args):
                clock.return_value = 300
                return 'late'
            self.fake.side_effect = late
            with self.assertRaisesRegex(worker.Failure,'lease_deadline'):
                session.process(packets(self.clip,0,20), authorize=lambda:True, lease_expires=time.time()+290)
        self.assertEqual(session.completed,0)

    def test_one_spawn_one_load_and_cleanup(self):
        self.infer_patch.stop()
        check = Mock(return_value=True)
        with patch('socket.socketpair', side_effect=PermissionError), patch.object(worker, '_child', synthetic_child), worker.Session('/fixture', {}, 'en') as session:
            for i in range(20):
                result = session.process(list(packets(self.clip, i, 20)), authorize=check,
                                         lease_expires=time.time()+290)
                self.assertEqual(result.text, '1')
                if i == 0:
                    child = session._recognizer.child
                if i < 19:
                    self.assertIs(child, session._recognizer.child)
                    self.assertTrue(child.is_alive())
            self.assertEqual(check.call_count, 40)
            self.assertIsNone(session._recognizer.child)
            self.assertIsNone(session._recognizer.incoming)
            self.assertIsNone(session._recognizer.outgoing)
            self.assertTrue(session._recognizer.closed)
            with self.assertRaises(ValueError):
                child.is_alive()  # Process handle was closed too.

    def test_private_timing_observes_iteration_and_reuse(self):
        self.infer_patch.stop()
        def authorize():
            time.sleep(0.01)
            return True
        with patch.object(worker, '_child', synthetic_child), worker.Session('/fixture', {}, 'en', timing=True) as session:
            for i in range(2):
                result = session.process(list(packets(self.clip, i, 2)), authorize=authorize,
                                         lease_expires=time.time()+290)
                self.assertEqual(result.text, 'private continuation final')
                timing = session.last_timing
                self.assertEqual(set(timing), {'total_ms', 'authorize_ms', 'assemble_ms', 'decode_ms',
                                              'exchange_ms', 'model_ms', 'model_cpu_ms', 'recognition_ms',
                                              'recognition_cpu_ms', 'model_loads', 'recognition_attempts',
                                              'segments', 'temperature_segments', 'positive_temperature_segments'})
                self.assertTrue(all(type(n) is int and n >= 0 for n in timing.values()))
                self.assertEqual(timing['model_loads'], 1-i)
                self.assertEqual(timing['recognition_attempts'], 1)
                self.assertEqual(timing['segments'], 3)
                self.assertEqual(timing['temperature_segments'], 2)
                self.assertEqual(timing['positive_temperature_segments'], 1)
                self.assertGreaterEqual(timing['recognition_ms'], 24)
                self.assertGreaterEqual(timing['authorize_ms'], 19)
                self.assertGreaterEqual(timing['exchange_ms'], timing['recognition_ms'])
                self.assertGreaterEqual(timing['total_ms'], timing['exchange_ms'] + timing['authorize_ms'])

    def test_timing_reset_on_denial(self):
        with worker.Session('/fixture', {}, timing=True) as session:
            session.process(list(packets(self.clip, 0, 2)), authorize=lambda:True, lease_expires=time.time()+290)
            previous = session.last_timing
            with self.assertRaisesRegex(worker.Failure, 'authorization'):
                session.process(list(packets(self.clip, 1, 2)), authorize=lambda:False, lease_expires=time.time()+290)
            self.assertIsNot(previous, session.last_timing)
            self.assertEqual(session.last_timing['decode_ms'], 0)
            self.assertEqual(session.last_timing['recognition_attempts'], 0)

    def test_warm_child_revocation_and_explicit_stop(self):
        self.infer_patch.stop()
        with patch.object(worker, '_child', synthetic_child):
            for stop in ('revocation', 'expired', 'close'):
                with worker.Session('/fixture', {}, 'en') as session:
                    session.process(packets(self.clip, 0, 2), authorize=lambda:True,
                                    lease_expires=time.time()+290)
                    if stop == 'close':
                        session.close()
                    else:
                        with self.assertRaisesRegex(worker.Failure, 'authorization|lease_deadline'):
                            session.process(packets(self.clip, 1, 2), authorize=lambda:False,
                                            lease_expires=time.time()+(290 if stop == 'revocation' else -1))
                    self.assertIsNone(session._recognizer.child)
                    self.assertEqual(session._recognizer.sequence, 1)

    def test_stale_reply_is_terminal(self):
        self.infer_patch.stop()
        with patch.object(worker, '_child', stale_child), self.assertRaisesRegex(worker.Failure, 'incomplete_frame'):
            self.session.process(packets(self.clip, 0, 2), authorize=lambda:True, lease_expires=time.time()+290)
        self.assertEqual(self.session.completed, 0)
        self.assertIsNone(self.session._recognizer.child)

    def test_unresponsive_child_deadline(self):
        self.infer_patch.stop()
        with patch.object(worker, '_child', delayed_child), self.assertRaisesRegex(worker.Failure, 'lease_deadline'):
            job = self.session.submit(packets(self.clip, 0, 2), authorize=lambda:True,
                                      lease_expires=time.time()+pipeline.REPORT_MARGIN+1)
            job.poll(5)
        self.assertTrue(self.session._lock.acquire(timeout=5))
        self.session._lock.release()
        self.assertIsNone(self.session._recognizer.child)
        self.assertEqual(self.session.completed, 0)

    def test_delayed_large_frame(self):
        self.infer_patch.stop()
        clip = LocalWorker.long_clip = voice_audio._encode(b'\x00\x40' * (worker.RATE*60))
        with patch.object(worker, '_child', delayed_child):
            job = self.session.submit(packets(clip,0,20),authorize=lambda:True, lease_expires=time.time()+150)
            self.assertIsNone(job.poll(1))
            result = job.poll(100)
            self.assertEqual(result.samples, worker.RATE*60)
            self.assertEqual(result.text, 'fixture'*25000)
            self.assertEqual(self.session.completed, 1)

    def test_incomplete_frame_and_cleanup(self):
        self.infer_patch.stop()
        ctx = Mock()
        reader = Mock()
        reader.recv.side_effect = EOFError()
        incoming, outgoing, writer = Mock(), Mock(), Mock()
        ctx.Pipe.side_effect = [(incoming, outgoing), (reader, writer)]
        with patch.object(worker.multiprocessing, 'get_context', return_value=ctx):
            with self.assertRaisesRegex(worker.Failure, 'incomplete_frame'):
                self.session.process(packets(self.clip,0,20),authorize=lambda:True,lease_expires=time.time()+290)
        ctx.Process.return_value.terminate.assert_called_once()
        ctx.Process.return_value.kill.assert_called_once()
        self.assertEqual(ctx.Pipe.call_count, 2)
        for c in ctx.Pipe.call_args_list:
            self.assertEqual(c.kwargs, {'duplex':False})
        for endpoint in (incoming, outgoing, reader, writer):
            endpoint.close.assert_called_once()



class StagedRecording(unittest.TestCase):
    def test_long_recording_one_notice_and_local_recovery(self):
        """Real codec, session, report sequencing and notice renderer, no network or model."""
        from types import SimpleNamespace
        from check_transfer_notice import VoiceNoticeTests, make_voice_progress
        from check_voice_audio import worker as source
        import voice_service

        lane = VoiceNoticeTests()
        self.addCleanup(lane.doCleanups)
        lane.setUp()
        from contextlib import closing
        with closing(lane.accounts.connect()) as db, db:
            voice_service.legacy_permissions.initialize(db)
        host = Mock()
        host.process.poll.return_value = None
        workers = SimpleNamespace(running={lane.ref: host}, voice_jobs=VoiceJobs(), storage=None)
        event = 'e' * 32
        notify = make_voice_progress(lane.accounts, lane.provider, lane.ref, 'generation',
                                     lane.chat, 'source', event, 'he', lane.access, direct=True)
        session = worker.Session('/fixture', {})
        attempts = [0] * 20
        renew = Mock(side_effect=lambda: time.time()+295)

        def call(action, index, offset=0, digest=None):
            return voice_service.transcribe_authorized(
                lane.accounts, workers, lane.ref, 'generation', lane.chat, 'source', 'en',
                lambda: None, notify=notify, renew=renew, event_ref=event,
                alias='test', all_access=lambda *_: True, part=index, byte_offset=offset,
                progress_action=action, part_digest=digest)

        def recognize(*args):
            attempts[index] += 1
            if index == 2 and attempts[index] < 3:
                raise pipeline.Failure('recognition_resource')
            return 'fixture'

        with patch.object(voice_service.archive_client, 'query', return_value='audio'), \
                patch('codex_sends.WorkerTextClient', return_value=source(1176)), \
                patch.object(worker, '_infer', side_effect=recognize):
            self.assertEqual(call('preflight', 0), dict(state='preflight', notice_confirmed=True))
            renew.assert_not_called()
            self.assertFalse(workers.voice_jobs.current)
            self.assertEqual(len(lane.operations), 1)
            for index in range(20):
                packets = []
                offset = 0
                deadline = time.monotonic()+120
                while True:
                    self.assertLess(time.monotonic(), deadline)
                    page = call('read', index, offset)
                    if page.get('state') == 'processing':
                        time.sleep(page['retry_after_seconds'])
                        continue
                    self.assertNotIn('error_code', page)
                    packets.append(page)
                    if page['part_complete']:
                        break
                    offset = page['next_byte_offset']
                digest = page['part_sha256']

                def authorized():
                    return call('verify', index, digest=digest) == dict(
                        state='authorized', part=index, part_sha256=digest)

                result = session.process(packets, lease_expires=page['lease_expires'],
                                         authorize=authorized)
                self.assertIsInstance(result, pipeline.Result)
                self.assertTrue(authorized())
                report = call('recognized', index, digest=digest)
                self.assertEqual((report['part'], report['part_sha256']), (index, digest))
                self.assertEqual((report['state'], report['progress_percent']),
                                 ('reported', 5*(index+1)))
            self.assertEqual(call('translating', 19, digest=digest)['state'], 'reported')

        self.assertEqual(session.samples, 1176 * worker.RATE)
        self.assertEqual(attempts, [1, 1, 3] + [1]*17)
        self.assertEqual(lane.operations[0][0], 'send_message')
        for operation, payload in lane.operations[1:]:
            self.assertEqual((operation, payload['message_id']), ('edit_transfer_notice', 'receipt'))
        labels = [p['text'] for _, p in lane.operations]
        self.assertTrue(all(any('א' <= c <= 'ת' for c in s) for s in labels))
        self.assertNotIn('%', labels[0])
        self.assertTrue(labels[-63].endswith('100%'))
        self.assertTrue(labels[-62].endswith(' 0%'))
        for index in range(20):
            sending, ready, reported = labels[-61+3*index:-58+3*index]
            self.assertNotEqual(sending, ready)
            self.assertTrue(sending.endswith(f' {index*5}%'))
            self.assertTrue(ready.endswith(f' {index*5}%'))
            self.assertTrue(reported.endswith(f' {(index+1)*5}%'))
        self.assertIn('מתרגם', labels[-1])


if __name__ == '__main__':
    unittest.main()
