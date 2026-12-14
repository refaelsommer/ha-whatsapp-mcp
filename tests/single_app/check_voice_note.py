"""Single-note response contract and guarded Linux service. No live tools."""
import json
import mmap
import os
from pathlib import Path
from select import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from check_voice_service_launch import ROOT, bundle, file_hash
from voice_audio import PreparedClip, chunk, _encode
sys.path.insert(0, str(ROOT/'clients'))
import dot_voice_note as note
import dot_voice_service as service
import dot_voice_whole as whole


TIMINGS = {'warm_start_ms', 'model_ready_ms', 'authorized_ms', 'wait_ms',
           'model_wait_ms', 'model_ms', 'decode_ms', 'recognition_ms'}


def projected(clip):
    return dict(chunk(clip, 0, note.PAGE), part=0, parts=1, gaps=0,
                lease_expires=int(time.time())+300)


class Contract(unittest.TestCase):
    def test_exact_categories(self):
        page = projected(PreparedClip(b'X'*11, 0, 11000*32))
        self.assertTrue(note.Note().add(page))
        for key, bad in dict(part=True, parts=2, gaps=1, byte_offset=2, byte_count=0,
                             part_bytes=False, part_complete=1, mime_type='text',
                             part_start_ms=3, part_end_ms=0, chunk_sha256='z',
                             lease_expires=1, part_sha256='z').items():
            with self.subTest(key=key), self.assertRaisesRegex(note.Refused, '^'+key+'$'):
                note.Note().add(dict(page, **{key:bad}))
        for change, code in ((dict(next_part=None),'page_shape'),(dict(window=8),'page_shape'),
                             (dict(part_sha256='0'*64),'whole_digest'),
                             (dict(audio_base64='?'),'encoding')):
            with self.assertRaisesRegex(note.Refused, code):
                note.Note().add(dict(page, **change))

    def test_offset_order_and_identity(self):
        data = PreparedClip(b'X'*(note.PAGE+17), 0, 70000*32)
        page = projected(data)
        last = dict(chunk(data,note.PAGE,note.PAGE),part=0,parts=1,gaps=0,lease_expires=page['lease_expires'])
        job = note.Note()
        self.assertFalse(job.add(page))
        for bad in [page, dict(last,part_sha256='0'*64),dict(last,part_end_ms=5)]:
            with self.assertRaises(note.Refused):
                job.add(bad)
        self.assertTrue(job.add(last))
        self.assertEqual(job.data,data)


class WarmChild(unittest.TestCase):
    """Exercise actual fork, pipe ordering and reap without model or service access."""

    def setUp(self):
        # The Linux-only service suite separately checks actual isolation.
        self.enterContext(patch.object(service, 'prctl'))
        saved = os.dup(0)
        self.addCleanup(os.close, saved)
        self.addCleanup(os.dup2, saved, 0)
        read, self.abort = os.pipe()
        self.addCleanup(os.close, self.abort)
        os.dup2(read, 0)
        os.close(read)
        self.state = self.enterContext(mmap.mmap(-1, 4))
        self.config = dict(model_dir='/fixture', model={}, ffmpeg={'path':shutil.which('ffmpeg')})

    def trial(self, fault=None):
        parent = os.getpid()
        state = self.state
        engine = object()

        def elapsed(_):
            # Relative offsets without relying on scheduling or wall speed.
            if os.getpid() == parent:
                return 30
            if not state[0]:
                return 1
            state[1] = 1
            return 45 if fault == 'slow' else 20

        def load(*args):
            assert os.getpid() != parent and not state[0]
            assert not select([4], [], [], 0)[0]  # no private frame before the grant
            state[0] = 1
            if fault == 'model':
                raise ValueError('local details')
            if fault in ('slow', 'cancel', 'deny'):
                # Hold warm-up until a real handoff, cancellation or denial.
                assert select([4], [], [], 5)[0]
            return engine

        def infer(model, pcm, language):
            assert state[2] and model is engine and len(pcm) == 1121540 and language is None
            state[3] += 1
            return 'synthetic'

        def acquire():
            # Never supply the audio to run_child before observing the warm-up.
            index = 1 if fault is None else 0
            until = time.monotonic() + 5
            while not state[index]:
                self.assertLess(time.monotonic(), until)
                time.sleep(.005)
            if fault == 'deny':
                raise note.Refused('denied')
            if fault == 'cancel':
                os.write(self.abort, b'!\n')
            state[2] = 1
            return (ROOT/'whatsapp_mcp/audio_check_wide.ogg').read_bytes(), 35048, note.PUBLIC_SHA

        with patch.object(whole.worker, '_load_model', load), patch.object(whole.worker, '_recognize', infer), \
             patch.object(note, 'elapsed', elapsed), patch.object(service, 'reap', wraps=service.reap) as reap:
            try:
                return note.run_child(service, self.config, 'auto', time.monotonic()+10, acquire, warm=True)
            finally:
                reap.assert_called_once()
                child = reap.call_args.args[0]['worker']
                with self.assertRaises(ChildProcessError):
                    os.waitpid(child, os.WNOHANG)

    def test_ready_before_authorization(self):
        result = self.trial()
        metrics = result['metrics']
        self.assertEqual(set(metrics), TIMINGS)
        self.assertEqual((metrics['wait_ms'], metrics['model_wait_ms']), (10, 0))
        self.assertEqual(self.state[3], 1)

    def test_late_model_holds_one_authorized_frame(self):
        metrics = self.trial('slow')['metrics']
        self.assertEqual((metrics['wait_ms'], metrics['model_wait_ms']), (0, 15))
        self.assertEqual(self.state[3], 1)

    def test_denial_while_loading(self):
        with self.assertRaisesRegex(note.Refused, '^denied$'):
            self.trial('deny')
        self.assertEqual(self.state[2:], b'\x00\x00')

    def test_cancel_before_handoff(self):
        with self.assertRaisesRegex(note.Refused, '^cancelled$'):
            self.trial('cancel')
        self.assertEqual(self.state[3], 0)

    def test_early_warm_failure(self):
        with self.assertRaisesRegex(note.Refused, '^model$'):
            self.trial('model')
        self.assertEqual(self.state[3], 0)


@unittest.skipUnless(sys.platform=='linux', 'Linux network isolation')
class Service(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        directory, python, _ = bundle(temp)
        if python.is_symlink():
            real = python.resolve()
            python.unlink()
            shutil.copyfile(real, python)
            python.chmod(0o500)
        # Substitute only the disposable model's text, not the decoder, transport or seal.
        worker = directory/'dot_voice_worker.py'
        with worker.open('a') as f:
            f.write("""
def _recognize(model, pcm, language, metrics=None):
    if language == 'en' and len(pcm)==1121540:
        return "The green bus arrived at 7 o'clock."
    assert language is None
    if len(pcm)==32000:
        __import__('time').sleep(30)
    return 'whole note'
""")
        manifest = directory/'manifest.json'
        config = json.loads(manifest.read_bytes())
        config['files'][worker.name] = file_hash(worker)
        manifest.write_text(json.dumps(config))
        app = temp/'note'
        app.mkdir(mode=0o700)
        for name in ['dot_voice_note.py','dot_voice_whole.py']:
            shutil.copyfile(ROOT/'clients'/name, app/name)
        shutil.copyfile(ROOT/'whatsapp_mcp/audio_check_wide.ogg', app/'audio_check_wide.ogg')
        pins = ROOT/'scripts/dot-voice-build/note.sha256'
        shutil.copyfile(pins,app/pins.name)
        cls.command = ['/bin/sh',ROOT/'scripts/dot-voice-build/launch-note.sh',python,file_hash(python),
                       directory,file_hash(manifest),app,file_hash(pins)]
        cls.pin = file_hash(manifest)

    def launch(self):
        self.seq = 0
        self.master, slave = os.openpty()
        self.addCleanup(os.close,self.master)
        self.addCleanup(os.close,slave)
        self.expiry = int(time.time())+130
        self.nonce = 'c'*32
        self.proc = subprocess.Popen([*self.command,str(self.expiry),'auto',self.nonce],env={},
            stdin=slave,stdout=slave,stderr=subprocess.DEVNULL,start_new_session=True)
        def cleanup():
            if self.proc.poll() is None:
                self.proc.terminate()
                self.proc.wait(timeout=8)
        self.addCleanup(cleanup)
        self.assertEqual(self.receive(),dict(state='ready',nonce=self.nonce,seq=0,
            lease_expires=self.expiry,language='auto',manifest=self.pin,public_closed=True,
            public_sha256=note.PUBLIC_SHA,phrase_sha256=note.ANCHOR))

    def receive(self):
        frame = bytearray()
        while not frame.endswith(b'\n'):
            if not select([self.master],[],[],.3)[0]:
                if self.proc.poll() is not None:
                    self.fail('unexpected exit '+str(self.proc.returncode))
                if time.time() > self.expiry-110:
                    self.fail('terminal timeout')
                continue
            frame.extend(os.read(self.master,15000))
            self.assertLessEqual(len(frame),15000)
        value = json.loads(frame)
        if value['state']!='failed':
            self.assertEqual((value['nonce'],value['seq']),(self.nonce,self.seq))
        return value

    def send(self, obj, abort=False):
        body = note.wire(obj)[:-1]
        while body:
            fragment,body=body[:note.FRAME],body[note.FRAME:]
            note.write(self.master,str(self.seq).encode()+b':'+(b'+' if body else b'=')+fragment+b'\n')
            self.seq += 1
            if abort and not body:
                time.sleep(.1)
                note.write(self.master,b'!\n')
            response=self.receive()
            if body:
                self.assertEqual(response['state'],'more')
        return response

    def exercise(self, seconds, fault=None):
        import check_voice_whole_route as route
        self.launch()
        # Actual owner service envelope/ledger, simulated source and permission backend.
        lane = route.WholeNoteRoute()
        self.addCleanup(lane.doCleanups)
        lane.setUp()
        self.addCleanup(lane.tearDown)
        clip = PreparedClip(_encode(b'\x00\x40'*(16000*seconds)),0,32000*seconds)
        lane.prepare.return_value=(clip,)
        page = lane.read()
        self.assertGreater(page['lease_expires'],self.expiry)
        while True:
            result = self.send(page)
            if page['part_complete']:
                break
            self.assertEqual(result['state'],'next')
            page = lane.read(byte_offset=result['byte_offset'])
        self.assertEqual(result['state'],'verify')
        self.assertEqual(result['byte_count'],len(clip))
        identity=dict(part=0,part_sha256=result['part_sha256'])
        grant=lane.call(progress_action='verify',**identity)
        if fault=='deny':
            grant['state']='denied'
        out=self.send(grant,abort=fault=='abort')
        if fault in ('deny','abort'):
            self.assertEqual(out,dict(state='failed',code='state' if fault=='deny' else 'cancelled'))
        else:
            self.assertEqual(out['state'],'recognized')
            self.assertNotIn('text',out)
            m=out['metrics']
            self.assertEqual(set(m), TIMINGS)
            self.assertTrue(all(type(v) is int and 0 <= v <= 130000 for v in m.values()))
            self.assertLessEqual(m['warm_start_ms'],m['model_ready_ms'])
            self.assertEqual(m['wait_ms']-m['model_wait_ms'],m['authorized_ms']-m['model_ready_ms'])
            verify=lane.call(progress_action='verify',**identity)
            report=lane.call(progress_action='recognized',**identity)
            if fault=='receipt':
                report['gaps']=1
            final=self.send(dict(verify=verify,report=report))
            if fault:
                self.assertEqual(final,dict(state='failed',code='gaps'))
            else:
                self.assertEqual((final['state'],final['closed'],final['text']),('done',True,'whole note'))
        self.assertEqual(self.proc.wait(timeout=8),2 if fault else 0)

    def test_short(self):
        self.exercise(11)

    def test_two_minutes(self):
        self.exercise(120)

    def test_revoke(self):
        self.exercise(11,'deny')

    def test_wrong_receipt(self):
        self.exercise(11,'receipt')

    def test_abort_during_child(self):
        self.exercise(1,'abort')

    def test_cancel_before_private_read(self):
        self.launch()
        note.write(self.master,b'!\n')
        self.assertEqual(self.receive(),dict(state='failed', code='cancelled'))
        self.assertEqual(self.proc.wait(timeout=8),2)


if __name__=='__main__':
    unittest.main()
