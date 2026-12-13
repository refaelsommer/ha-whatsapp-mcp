"""Private Dot cloud only. Pass structured chunks in memory under one verified invocation.

The caller verifies environment, manifest authenticity, live lease and authorization.
Deny network egress in the runtime. Never print the returned transcript or pass media
on a command line. Create one Session per invocation. No messaging or HA calls here.
"""
from base64 import b64decode
from dataclasses import dataclass, field
from hashlib import sha256
from importlib.metadata import version
import multiprocessing
import os
from pathlib import Path
import subprocess
from threading import Lock

MODEL_REVISION = '536b0662742c02347bc0e980a01041f333bce120'
WEIGHTS = '3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671'
MODEL_FILES = {'model.bin', 'config.json', 'vocabulary.txt', 'tokenizer.json'}
MAX_PART = 500 * 1024
MAX_CHUNK = 96 * 1024
RATE = 16000
MAX_SECONDS = 2700
MAX_PART_SECONDS = MAX_SECONDS // 20 + 2
DECODE_TIMEOUT = 30
INFERENCE_TIMEOUT = 180


class Failure(Exception):
    """Only a fixed stage label may cross the diagnostic boundary."""


@dataclass(frozen=True)
class Result:
    part: int
    parts: int
    part_sha256: str
    samples: int
    text: str = field(repr=False)


def _require(condition, stage):
    if not condition:
        raise Failure(stage)


def _assemble(chunks, index, total):
    data = bytearray()
    done = False
    for item in chunks:
        _require(not done and isinstance(item, dict), 'sequence')
        for key in ('part', 'parts', 'byte_offset', 'byte_count', 'part_bytes'):
            _require(type(item.get(key)) is int, 'metadata')
        if not data:
            total = total or item['parts']
            size = item['part_bytes']
            digest = item.get('part_sha256')
            _require(0 <= index < total <= 20 and 0 < size <= MAX_PART, 'metadata')
        _require(item['part'] == index and item['parts'] == total and
                 item['byte_offset'] == len(data), 'sequence')
        _require(item.get('mime_type') == 'audio/ogg' and item['part_bytes'] == size and
                 item.get('part_sha256') == digest, 'metadata')
        encoded = item.get('audio_base64')
        _require(isinstance(encoded, str) and len(encoded) <= 4 * MAX_CHUNK // 3, 'chunk')
        try:
            block = b64decode(encoded, validate=True)
        except ValueError:
            raise Failure('chunk') from None
        _require(0 < len(block) == item['byte_count'] <= MAX_CHUNK and
                 sha256(block).hexdigest() == item.get('chunk_sha256'), 'chunk')
        data.extend(block)
        done = len(data) == size
        _require(len(data) <= size and item.get('part_complete') is done, 'sequence')
        expected = {} if done else {'next_byte_offset': len(data)}
        if done and index + 1 < total:
            expected['next_part'] = index + 1
        for key in ('next_byte_offset', 'next_part'):
            if key in expected:
                _require(type(item.get(key)) is int and item[key] == expected[key], 'sequence')
            else:
                _require(key not in item, 'sequence')
    _require(done, 'incomplete')
    _require(sha256(data).hexdigest() == digest, 'integrity')
    return bytes(data), total, digest


def _decode(data):
    _require(data.startswith(b'OggS') and b'OpusHead' in data[:100], 'decode')
    try:
        pcm = subprocess.check_output([
            'ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-protocol_whitelist', 'pipe',
            '-max_alloc', '67108864', '-threads', '1', '-f', 'ogg', '-i', 'pipe:0',
            '-map', '0:a:0', '-ar', str(RATE), '-ac', '1', '-t', str(MAX_PART_SECONDS + 1),
            '-fs', str((MAX_PART_SECONDS + 1) * RATE * 2), '-f', 's16le', 'pipe:1'],
            input=data, stderr=subprocess.DEVNULL, timeout=DECODE_TIMEOUT,
            cwd='/', env={'PATH': os.environ['PATH']})
    except subprocess.TimeoutExpired:
        raise Failure('decode_timeout') from None
    except (OSError, subprocess.SubprocessError):
        raise Failure('decode') from None
    _require(0 < len(pcm) <= MAX_PART_SECONDS * RATE * 2 and not len(pcm) % 2, 'duration')
    return pcm


def _child(pipe, pcm, folder, hashes, language):
    stage = 'model'
    try:
        os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
        if version('faster-whisper') != '1.2.1' or set(hashes) != MODEL_FILES or hashes['model.bin'] != WEIGHTS:
            raise Failure(stage)
        root = Path(folder)
        if not root.is_absolute() or {p.name for p in root.iterdir()} != MODEL_FILES:
            raise Failure(stage)
        for filename in MODEL_FILES:
            path = root / filename
            if path.is_symlink() or not path.is_file():
                raise Failure(stage)
            digest = sha256()
            with path.open('rb') as source:
                for block in iter(lambda: source.read(1024 * 1024), b''):
                    digest.update(block)
            if digest.hexdigest() != hashes[filename]:
                raise Failure(stage)
        import numpy as np
        from faster_whisper import WhisperModel
        model = WhisperModel(str(root), device='cpu', compute_type='int8', cpu_threads=2,
                             num_workers=1, local_files_only=True)
        stage = 'recognition'
        audio = np.frombuffer(pcm, dtype='<i2').astype(np.float32) / 32768
        # Remove only leading/trailing silence. Keep quiet gaps between speakers.
        frame = RATE // 50
        active = np.flatnonzero(np.maximum.reduceat(np.abs(audio), np.arange(0, len(audio), frame)) > 0.001)
        if not active.size:
            stage = 'no_speech'
            raise Failure(stage)
        audio = audio[max(0, active[0]*frame - RATE//2):(active[-1]+1)*frame + RATE//2]
        segments, _ = model.transcribe(audio, language=language, beam_size=5,
                                       condition_on_previous_text=False, vad_filter=False)
        text = ' '.join(segment.text.strip() for segment in segments).strip()
        pipe.send((None, text) if text else ('no_speech', ''))
    except Exception:
        pipe.send((stage, ''))
    finally:
        pipe.close()


def _infer(pcm, folder, hashes, language):
    ctx = multiprocessing.get_context('spawn')
    reader, writer = ctx.Pipe(duplex=False)
    child = ctx.Process(target=_child, args=(writer, pcm, folder, hashes, language))
    try:
        child.start()
        writer.close()
        _require(reader.poll(INFERENCE_TIMEOUT), 'recognition_timeout')
        error, text = reader.recv()
        if error:
            raise Failure(error)
        return text
    finally:
        writer.close()
        reader.close()
        if child.pid:
            child.join(1)
            if child.is_alive():
                child.kill()
                child.join()
            child.close()


class Session:
    """After process returns, report recognized once before reading another part."""
    def __init__(self, model_dir, verified_hashes, language=None):
        _require(language in (None, 'he', 'en'), 'language')
        self._config = model_dir, dict(verified_hashes), language
        self.completed = self.samples = self.total = 0
        self.failed = False
        self._lock = Lock()

    def process(self, chunks):
        _require(self._lock.acquire(False), 'busy')
        try:
            _require(not self.failed and (not self.total or self.completed < self.total), 'closed')
            self.failed = True
            stage = 'transfer'
            try:
                data, self.total, digest = _assemble(chunks, self.completed, self.total)
                stage = 'decode'
                pcm = _decode(data)
                count = len(pcm) // 2
                _require(self.samples + count <= RATE * MAX_SECONDS, 'duration')
                stage = 'recognition'
                text = _infer(pcm, *self._config)
                _require(isinstance(text, str) and text.strip(), 'no_speech')
            except Failure:
                raise
            except Exception:
                raise Failure(stage) from None
            result = Result(self.completed, self.total, digest, count, text)
            self.samples += count
            self.completed += 1
            self.failed = False
            return result
        finally:
            self._lock.release()
