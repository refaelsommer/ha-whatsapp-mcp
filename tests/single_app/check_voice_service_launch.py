"""Exercise the installed supervisor on Linux with a disposable offline bundle.

Real Python/Node, terminal, seal, pipes, decoder and receipt loop. The disposable
copy substitutes the model weights and inference only. No user data or downloads.
"""
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import secrets
from select import select
import shutil
import signal
import subprocess
import sys
import tempfile
import termios
import time
import unittest
import venv

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'whatsapp_mcp'))
from voice_audio import CHECK_PCM_BYTES, PreparedClip, WIDE_CHUNK_BYTES, _encode, chunk

FILES = ('dot_voice_service.py', 'dot_voice_node.mjs', 'dot_voice_host.mjs',
         'dot_voice_authority.mjs', 'dot_voice_courier.mjs', 'dot_voice_relay.mjs',
         'dot_voice_public.mjs', 'dot_voice_parallel.py', 'dot_voice_worker.py',
         'dot_voice_bridge.py', 'voice_pipeline.py')


def file_hash(path):
    with path.open('rb') as stream:
        return sha256(stream.read()).hexdigest()


def pinned_executable(path, version=None):
    return dict(path=str(path), sha256=file_hash(path), **({'version': version} if version else {}))


def bundle(root):
    py = root / 'venv'
    venv.EnvBuilder(with_pip=False, symlinks=True).create(py)
    python = py / 'bin' / 'python'
    site = Path(subprocess.check_output(
        [python, '-I', '-B', '-c', 'import sysconfig;print(sysconfig.get_path("purelib"))'],
        text=True).strip())
    info = site / 'faster_whisper-1.2.1.dist-info'
    info.mkdir()
    (info / 'METADATA').write_text('Metadata-Version: 2.1\nName: faster-whisper\nVersion: 1.2.1\n')
    (site / 'faster_whisper.py').write_text("""
import errno
import socket
class WhisperModel:
    def __init__(self, folder, **options):
        assert options['local_files_only'] is True
        for create in (socket.socket, socket.socketpair):
            try:
                create()
            except OSError as error:
                assert error.errno == errno.EPERM
            else:
                raise AssertionError('missing inherited network seal')
""")
    model = root / 'model'
    model.mkdir(mode=0o700)
    for name in ('config.json', 'model.bin', 'vocabulary.txt', 'tokenizer.json'):
        (model / name).write_bytes(b'synthetic')
        (model / name).chmod(0o600)
    model_hashes = {p.name:file_hash(p) for p in model.iterdir()}
    directory = root / 'bundle'
    directory.mkdir(mode=0o700)
    for name in FILES:
        source = ROOT / ('whatsapp_mcp' if name == 'voice_pipeline.py' else 'clients') / name
        shutil.copyfile(source, directory / name)
        (directory / name).chmod(0o600)
    with (directory / 'dot_voice_worker.py').open('a') as output:
        output.write(f"""
WEIGHTS = {model_hashes['model.bin']!r}
def _recognize(model, pcm, language, metrics=None):
    assert language == 'en'
    assert len(pcm) == 2 * RATE or 35 * RATE * 2 <= len(pcm) <= 36 * RATE * 2
    return 'synthetic result'
""")
    # Tool-cache binaries can be group writable. Install an isolated,
    # non-writable copy exactly as required by the supervisor.
    installed = Path(shutil.which('node')).resolve()
    node = root / 'node'
    shutil.copyfile(installed, node)
    node.chmod(0o500)
    assert file_hash(node) == file_hash(installed)
    media = Path(shutil.which('ffmpeg')).resolve()
    manifest = dict(version=1, python=pinned_executable(python, platform.python_version()),
                    node=pinned_executable(node, subprocess.check_output([node,'--version'],text=True).strip()),
                    ffmpeg=pinned_executable(media), model_dir=str(model), model=model_hashes,
                    files={name:file_hash(directory / name) for name in FILES})
    config = directory / 'manifest.json'
    config.write_text(json.dumps(manifest,sort_keys=True))
    config.chmod(0o600)
    return directory, python, file_hash(config)


@unittest.skipUnless(sys.platform == 'linux', 'Linux seccomp required')
class ServiceLaunch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        cls.directory, cls.python, cls.pin = bundle(root)
        pcm = b'\x00\x40'*16000
        cls.clip = PreparedClip(_encode(pcm), 0, len(pcm))
        assert cls.clip.end_ms == 1000

    def launch(self, *, pin=None, language='en', width=8, lease=240, hard=600, extra_env=None, mode=None):
        self.mode = mode
        self.now = int(time.time())
        self.nonce = secrets.token_hex(16)
        self.expiry = self.now + lease
        self.deadline = self.now + hard
        self.buffer = b''
        self.sequence = 0
        self.master, self.slave = os.openpty()
        self.addCleanup(os.close, self.master)
        self.addCleanup(os.close, self.slave)
        self.proc = subprocess.Popen([
            self.python, '-I', '-B', self.directory / 'dot_voice_service.py', pin or self.pin,
            language, str(width), str(self.expiry), str(self.deadline), self.nonce,
            *([mode] if mode else [])],
            env={'LANG':'C.UTF-8', 'UCX_VFS_ENABLE':'n', **(extra_env or {})},
            start_new_session=True,
            stdin=self.slave, stdout=self.slave, stderr=subprocess.PIPE)
        self.addCleanup(self.cleanup_process, self.proc)

    def admission_diagnostic(self):
        # Probe only the disposable test bundle. No worker, terminal, command
        # traffic or private environment. Print only safe stage/line numbers.
        code = '''
from pathlib import Path
import sys
sys.path.insert(0,sys.argv[1])
import dot_voice_service as s
stage = 'seal'
try:
    s.seal()
    stage = 'bundle'
    s.check_bundle(sys.argv[2])
    print('seal and bundle passed, inspect child startup')
except BaseException as exc:
    line = exc.__traceback__
    while line:
        if Path(line.tb_frame.f_code.co_filename).name=='dot_voice_service.py':
            print(stage,line.tb_frame.f_code.co_name,line.tb_lineno,type(exc).__name__)
        line = line.tb_next
'''
        probe = subprocess.run([self.python,'-I','-B','-c',code,self.directory,self.pin],
            env={'LANG':'C.UTF-8','UCX_VFS_ENABLE':'n'},capture_output=True,text=True,timeout=15)
        return probe.stdout[:200]

    @staticmethod
    def cleanup_process(proc):
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=5)
        proc.stderr.close()

    def receive(self):
        deadline = time.monotonic()+15
        while b'\n' not in self.buffer:
            remaining = deadline-time.monotonic()
            self.assertGreater(remaining,0,'terminal deadline exceeded')
            if select([self.master],[],[],min(.25,remaining))[0]:
                self.buffer += os.read(self.master,32768)
                self.assertLessEqual(len(self.buffer),65536)
            else:
                if self.proc.poll() is not None:
                    self.fail('unexpected supervisor exit: '+self.admission_diagnostic())
        line, self.buffer = self.buffer.split(b'\n',1)
        self.assertLess(len(line),32768)
        return json.loads(line)

    def ready(self, mode=None):
        self.launch(mode=mode)
        self.assertEqual(self.receive(), dict(state='ready',nonce=self.nonce,manifest=self.pin,
                         language='en',width=8,lease_expires=self.expiry,deadline=self.deadline,
                         **({'mode':mode} if mode else {})))
        self.assertFalse(termios.tcgetattr(self.master)[3] & (termios.ECHO|termios.ICANON))

    def send(self, data='', corrupt=False):
        self.sequence += 1
        wire = json.dumps(dict(seq=self.sequence, data=data,
                               sha256='0'*64 if corrupt else sha256(data.encode()).hexdigest())).encode()+b'\n'
        self.write_frame(wire)

    def write_frame(self, wire):
        self.assertLessEqual(len(wire),32768)
        while wire:
            self.assertTrue(select([], [self.master], [], 2)[1])
            wire = wire[os.write(self.master,wire):]

    def exchange(self, reply=None):
        data = '' if reply is None else json.dumps(dict(id=self.request_id,reply=reply))+'\n'
        deadline = time.monotonic()+15
        while time.monotonic() < deadline:
            self.send(data[:32000])
            data = data[32000:]
            response = self.receive()
            self.assertEqual(response['seq'],self.sequence)
            frame = response['data']
            self.assertEqual(response['sha256'],sha256(frame.encode()).hexdigest())
            if frame:
                self.assertFalse(data, 'unexpected command before complete reply')
                self.assertEqual(frame.count('\n'),1)
                self.assertTrue(frame.endswith('\n'))
                value = json.loads(frame)
                self.request_id = value.get('id')
                return value
        self.fail('worker command deadline exceeded')

    def stop(self, worker):
        os.write(self.master,b'!\n')
        expected = dict(state='closed',nonce=self.nonce,node=0,worker=worker)
        if self.mode == 'relay-v1':
            expected['peer'] = 0
        self.assertEqual(self.receive(),expected)
        self.assertEqual(self.proc.wait(timeout=5),0)
        self.assertFalse(self.buffer)
        self.assertFalse(self.proc.stderr.read())

    def test_real_terminal_roundtrip_with_synthetic_inference(self):
        self.ready()
        self.single_part_roundtrip()

    def test_sealed_relay_roundtrip_with_synthetic_inference(self):
        self.ready('relay-v1')
        self.single_part_roundtrip()

    def test_relay_fragmented_page_and_continuation(self):
        raw = (ROOT / 'whatsapp_mcp' / 'audio_check_wide.ogg').read_bytes()
        self.assertGreater(len(raw), WIDE_CHUNK_BYTES)
        self.ready('relay-v1')
        self.single_part_roundtrip(PreparedClip(raw,0,CHECK_PCM_BYTES))

    def single_part_roundtrip(self, clip=None):
        clip = self.clip if clip is None else clip
        self.assertEqual(self.exchange(),dict(id=1,command=['next',0,0]))
        digest = sha256(clip).hexdigest()
        for index, offset in enumerate(range(0,len(clip),WIDE_CHUNK_BYTES), start=1):
            page = dict(chunk(clip,offset,WIDE_CHUNK_BYTES),part=0,parts=1,window=8,
                        lease_expires=self.expiry)
            expected = ['check',0,digest] if page['part_complete'] else ['next',0,offset+WIDE_CHUNK_BYTES]
            self.assertEqual(self.exchange(page),dict(id=index+1,command=expected))
        authorized = dict(state='authorized',part=0,part_sha256=digest)
        self.assertEqual(self.exchange(authorized),dict(id=index+2,command=['check',0,digest]))
        self.assertEqual(self.exchange(authorized),dict(id=index+3,command=['result',0,digest]))
        final = self.exchange(dict(state='reported',stage='recognition',completed=1,gaps=0,
            progress_percent=100,part=0,part_sha256=digest,lease_expires=self.expiry))
        self.assertEqual(final['op'],'done')
        self.assertEqual(final['outcome']['results'],[dict(part=0,start_ms=0,end_ms=clip.end_ms,
                                                           text='synthetic result')])
        self.stop(0)

    def test_public_proof_over_guarded_terminal(self):
        self.ready('public-v1')
        clip = (ROOT / 'whatsapp_mcp' / 'audio_check_wide.ogg').read_bytes()
        pages = (clip[:WIDE_CHUNK_BYTES], clip[WIDE_CHUNK_BYTES:])
        count = 0
        for index, raw in enumerate(pages):
            encoded = b64encode(raw)
            for offset in range(0, len(encoded), 32000):
                body = encoded[offset:offset+32000]
                self.write_frame(f'{index}:{offset}:'.encode()+body+b'\n')
                count += 1
                self.assertEqual(self.receive(), dict(page=index, received=offset+len(body),
                                                      complete=count==10))
        self.assertEqual(count,10)
        until = time.monotonic()+15
        while True:
            self.assertLess(time.monotonic(),until)
            self.write_frame(b'P\n')
            result = self.receive()
            if result != {'state':'pending'}:
                break
        self.assertEqual(result,dict(state='public_result',reads=2,checks=2,reports=1,
            phrase_sha256=sha256(b'synthetic result').hexdigest()))
        self.stop(0)

    def test_stop_during_first_read(self):
        self.ready()
        self.assertEqual(self.exchange(),dict(id=1,command=['next',0,0]))
        self.stop(2)

    def test_relay_stop_during_first_read(self):
        self.ready('relay-v1')
        self.assertEqual(self.exchange(),dict(id=1,command=['next',0,0]))
        self.stop(2)

    def test_reject_bad_digest(self):
        for mode in (None,'relay-v1'):
            with self.subTest(mode=mode):
                self.ready(mode)
                self.send(corrupt=True)
                self.assertNotEqual(self.proc.wait(timeout=10),0)

    def assert_refused(self, **options):
        self.launch(**options)
        self.assertNotEqual(self.proc.wait(timeout=10),0)
        if select([self.master],[],[],0)[0]:
            self.assertNotIn(b'ready',os.read(self.master,32768))

    def test_refuse_invalid_admission(self):
        for options in (dict(pin='0'*64),dict(language='invalid'),dict(language='he',mode='public-v1'),
                        dict(mode='relay-v2'),dict(width=1),
                        dict(lease=1),dict(hard=3700),dict(hard=120),
                        dict(extra_env={'UCX_VFS_ENABLE':'y'}),dict(extra_env={'UNEXPECTED':'1'})):
            with self.subTest(options=options):
                self.assert_refused(**options)

    def test_refuse_writable_or_redirected_model(self):
        path = self.directory.parent / 'model' / 'model.bin'
        target = self.directory.parent / 'copy'
        try:
            path.chmod(0o666)
            self.assert_refused()
            path.chmod(0o600)
            path.rename(target)
            path.symlink_to(target)
            self.assert_refused()
        finally:
            if target.exists():
                target.replace(path)
            path.chmod(0o600)

    def test_refuse_tampered_module(self):
        for name, mode in (('dot_voice_host.mjs',None), ('dot_voice_relay.mjs','relay-v1')):
            with self.subTest(name=name):
                path = self.directory / name
                original = path.read_bytes()
                try:
                    path.write_bytes(original+b' ')
                    self.assert_refused(mode=mode)
                finally:
                    path.write_bytes(original)


if __name__ == '__main__':
    unittest.main()
