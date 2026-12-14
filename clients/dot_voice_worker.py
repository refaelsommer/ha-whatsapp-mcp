"""Private Dot cloud only. Pass structured chunks in memory under one verified invocation.

The caller verifies environment, manifest authenticity, live lease and authorization.
Deny network egress in the runtime. Never print the returned transcript or pass media
on a command line. Create one Session per invocation. No messaging or HA calls here.
"""
from base64 import b64decode
from voice_pipeline import (Attempt, Failure, Gap, MAX_LEASE_SECONDS, Part, Pending, Result,
                            TranscriptionPipeline, authorize_assembly,
                            require as _require, remaining as _remaining)
import errno
from hashlib import sha256
from importlib.metadata import version
import multiprocessing
import os
from pathlib import Path
import subprocess
from threading import Lock, Thread, local
from time import perf_counter_ns, process_time_ns
from concurrent.futures import Future


MODEL_REVISION = '536b0662742c02347bc0e980a01041f333bce120'
WEIGHTS = '3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671'
MODEL_FILES = {'model.bin', 'config.json', 'vocabulary.txt', 'tokenizer.json'}
MAX_PART = 500 * 1024
MAX_CHUNK = 192 * 1024
RATE = 16000
MAX_SECONDS = 2700
MAX_PART_SECONDS = MAX_SECONDS // 20 + 2
DECODE_TIMEOUT = 30


_CHILD_CLOCKS = ('model', 'model_cpu', 'recognition', 'recognition_cpu')
_CHILD_COUNTS = ('model_loads', 'recognition_attempts', 'segments', 'temperature_segments',
                 'positive_temperature_segments')
_LOCAL_CLOCKS = ('total', 'authorize', 'assemble', 'decode', 'exchange')


def _measure(metrics, stage, operation, *args):
    """Accumulate nanoseconds over confirmed retries. CPU spans child threads."""
    if metrics is None:
        return operation(*args)
    start = perf_counter_ns()
    if stage in _CHILD_CLOCKS:
        cpu = process_time_ns()
    try:
        return operation(*args)
    finally:
        metrics[stage] += perf_counter_ns() - start
        if stage in _CHILD_CLOCKS:
            metrics[stage + '_cpu'] += process_time_ns() - cpu


_lane = local()


def _segment_text(segments, metrics):
    # Positive final temperature is observable, the number of decoder retries
    # is not. Never keep a segment or its tokens in diagnostics.
    signal = getattr(_lane, 'signal', None)
    for ordinal, segment in enumerate(segments, 1):
        if signal:
            signal(ordinal)
        if metrics is not None:
            metrics['segments'] += 1
            temperature = getattr(segment, 'temperature', None)
            if type(temperature) in (float, int) and 0 <= temperature <= 1:
                metrics['temperature_segments'] += 1
                metrics['positive_temperature_segments'] += int(temperature > 0)
        yield segment.text.strip()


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
            start, end = item.get('part_start_ms'), item.get('part_end_ms')
            _require(type(start) is int and type(end) is int, 'metadata')
            _require(0 <= index < total <= 20 and 0 < size <= MAX_PART, 'metadata')
        _require(item['part'] == index and item['parts'] == total and
                 item['byte_offset'] == len(data), 'sequence')
        _require(item.get('mime_type') == 'audio/ogg' and item['part_bytes'] == size and
                 item.get('part_sha256') == digest, 'metadata')
        _require(item.get('part_start_ms') == start and item.get('part_end_ms') == end, 'metadata')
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
    return bytes(data), Part(index, total, start, end, digest)


class _Decoders:
    """All ffmpeg children for one invocation, including parallel decode lanes."""
    def __init__(self):
        self._lock = Lock()
        self._children = set()
        self._closed = False

    def close(self):
        # Serialize closure with spawn and registration. Kill every lane before
        # waiting for any one of them. The I/O threads own the pipe descriptors.
        with self._lock:
            self._closed = True
            for child in self._children:
                child.kill()
            for child in self._children:
                child.wait()

    def run(self, command, data, deadline):
        with self._lock:
            _require(not self._closed, 'closed')
            _remaining(deadline)
            child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, cwd='/', env={'PATH': os.environ['PATH']})
            self._children.add(child)
        try:
            with child:
                try:
                    output, _ = child.communicate(data, timeout=min(DECODE_TIMEOUT, _remaining(deadline)))
                finally:
                    if child.returncode is None:
                        child.kill()
                _require(child.returncode == 0, 'decode')
                return output
        finally:
            with self._lock:
                self._children.discard(child)
                _require(not self._closed, 'closed')


def _decode(data, deadline, decoders):
    _require(data.startswith(b'OggS') and b'OpusHead' in data[:100], 'decode')
    try:
        pcm = decoders.run([
            'ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-protocol_whitelist', 'pipe',
            '-max_alloc', '67108864', '-threads', '1', '-f', 'ogg', '-i', 'pipe:0',
            '-map', '0:a:0', '-ar', str(RATE), '-ac', '1', '-t', str(MAX_PART_SECONDS + 1),
            '-fs', str((MAX_PART_SECONDS + 1) * RATE * 2), '-f', 's16le', 'pipe:1'],
            data, deadline)
    except subprocess.TimeoutExpired:
        _remaining(deadline)
        raise Failure('decode_timeout') from None
    except (OSError, subprocess.SubprocessError):
        raise Failure('decode') from None
    _require(0 < len(pcm) <= MAX_PART_SECONDS * RATE * 2 and not len(pcm) % 2, 'duration')
    return pcm


MAX_WINDOW_PARTS = 8


def _load_model(folder, hashes, *, num_workers=1, cpu_threads=2):
    _require(type(num_workers) is int and type(cpu_threads) is int and
             ((num_workers, cpu_threads) == (1, 2) or
              (1 <= num_workers <= MAX_WINDOW_PARTS and cpu_threads == 1)), 'model')
    os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
    if version('faster-whisper') != '1.2.1' or set(hashes) != MODEL_FILES or hashes['model.bin'] != WEIGHTS:
        raise Failure('model')
    root = Path(folder)
    if not root.is_absolute() or {p.name for p in root.iterdir()} != MODEL_FILES:
        raise Failure('model')
    for filename in MODEL_FILES:
        path = root / filename
        if path.is_symlink() or not path.is_file():
            raise Failure('model')
        digest = sha256()
        with path.open('rb') as source:
            for block in iter(lambda: source.read(1024 * 1024), b''):
                digest.update(block)
        if digest.hexdigest() != hashes[filename]:
            raise Failure('model')
    from faster_whisper import WhisperModel
    return WhisperModel(str(root), device='cpu', compute_type='int8', cpu_threads=cpu_threads,
                         num_workers=num_workers, local_files_only=True)


def _transcribe(model, audio, language):
    # One beam search per window. Keep provider sampling retries separate
    # from the shared pipeline's bounded recovery for transient local errors.
    return model.transcribe(audio, language=language, beam_size=5, temperature=0.0,
                            condition_on_previous_text=False, vad_filter=False)


def _recognize(model, pcm, language, metrics=None):
    import numpy as np
    audio = np.frombuffer(pcm, dtype='<i2').astype(np.float32) / 32768
    # Remove only leading/trailing silence. Keep quiet gaps between speakers.
    frame = RATE // 50
    active = np.flatnonzero(np.maximum.reduceat(np.abs(audio), np.arange(0, len(audio), frame)) > 0.001)
    if not active.size:
        raise Failure('no_speech')
    audio = audio[max(0, active[0]*frame - RATE//2):(active[-1]+1)*frame + RATE//2]
    try:
        segments, _ = _transcribe(model, audio, language)
        text = ' '.join(_segment_text(segments, metrics)).strip()
    except OSError as exc:
        # Only a confirmed local resource error, never an ambiguous pipe failure.
        if exc.errno == errno.EAGAIN:
            raise Failure('recognition_resource') from None
        raise
    _require(bool(text), 'no_speech')
    return text


def _child(incoming, outgoing, folder, hashes, language, timing, *, model=None):
    """A single invocation owns this process. Retain no part or text between calls."""
    shared = model is not None
    wait = MAX_LEASE_SECONDS
    try:
        while incoming.poll(wait):
            sequence, deadline, pcm = incoming.recv()
            metrics = dict.fromkeys(_CHILD_CLOCKS + _CHILD_COUNTS, 0) if timing else None
            stage = 'model'
            text = ''
            try:
                _remaining(deadline)
                if model is None:
                    if timing:
                        metrics['model_loads'] += 1
                    model = _measure(metrics, 'model', _load_model, folder, hashes)
                _remaining(deadline)
                stage = 'recognition'
                if timing:
                    metrics['recognition_attempts'] += 1
                if shared:
                    _lane.signal = lambda n: outgoing.send((sequence, 'segment', n))
                try:
                    text = _measure(metrics, 'recognition', _recognize, model, pcm, language, metrics)
                finally:
                    if shared:
                        del _lane.signal
                _remaining(deadline)
                stage = None
            except Failure as exc:
                stage = str(exc)
            except Exception:
                pass  # Never send exception details or PCM to the controller.
            outgoing.send((sequence, stage, text if not stage else '', metrics))
            del pcm, text
            if stage and stage != 'recognition_resource' and not (shared and stage == 'no_speech'):
                return
            wait = MAX_LEASE_SECONDS if shared else _remaining(deadline)
    except (Failure, EOFError, OSError):
        pass
    finally:
        incoming.close()
        outgoing.close()


def _exchange(outgoing, incoming, request, frame, *, signal=None):
    # Both writing PCM and reading the entire reply can block. One thread owns
    # the exchange across all controller yields; never resend on a short poll.
    try:
        outgoing.send(request)
        while True:
            value = incoming.recv()
            if type(value) is tuple and len(value) == 3:
                _require(signal is not None and value[:2] == (request[0], 'segment'),
                         'incomplete_frame')
                signal(value[2])
                continue
            frame.set_result(value)
            return
    except Failure as exc:
        frame.set_exception(exc)
    except Exception:
        frame.set_exception(Failure('incomplete_frame'))


class _Recognizer:
    """One in-flight exchange. No pool, no shared mutable model across owners."""
    def __init__(self, config):
        self.config = config
        self.child = self.outgoing = self.incoming = None
        self.metrics = None
        self.sequence = 0
        self.deadline = None
        self.lock = Lock()
        self.closed = False

    def _stop(self, abort):
        for endpoint in (self.outgoing, self.incoming):
            if endpoint is not None:
                endpoint.close()
        self.outgoing = self.incoming = None
        child, self.child = self.child, None
        if child is not None:
            if child.pid:
                if not abort:
                    child.join(1)
                if child.is_alive():
                    child.terminate()
                    child.join(1)
                    if child.is_alive():
                        child.kill()
                        child.join(1)
            if not child.is_alive():
                child.close()

    def close(self, abort=True):
        with self.lock:
            self.closed = True
            self._stop(abort)

    def exchange(self, pcm, deadline):
        frame = Future()
        with self.lock:
            _require(not self.closed, 'closed')
            if self.child is not None:
                try:
                    _remaining(self.deadline)
                except Failure:
                    # The last result was collected. A later authorized part can
                    # have a renewed lease after the idle child has retired.
                    self._stop(True)
            _remaining(deadline)
            if self.child is None:
                ctx = multiprocessing.get_context('spawn')
                # The sealed private host denies socketpair, including duplex Pipe.
                reader, self.outgoing = ctx.Pipe(duplex=False)
                try:
                    self.incoming, writer = ctx.Pipe(duplex=False)
                    try:
                        self.child = ctx.Process(target=_child, args=(reader, writer, *self.config), daemon=True)
                        self.child.start()
                    finally:
                        writer.close()
                finally:
                    reader.close()
            self.deadline = deadline
            self.sequence += 1
            request = (self.sequence, deadline, pcm)
            pump = Thread(target=_exchange, args=(self.outgoing, self.incoming, request, frame), daemon=True)
            pump.start()
        try:
            sequence, error, text, metrics = frame.result(timeout=_remaining(deadline))
            _remaining(deadline)
            _require(sequence == self.sequence, 'incomplete_frame')
            if self.metrics is not None:
                for key in _CHILD_CLOCKS + _CHILD_COUNTS:
                    if isinstance(metrics, dict) and type(metrics.get(key)) is int:
                        self.metrics[key] += metrics[key]
            if error:
                raise Failure(error)
            return text
        except TimeoutError:
            self.close()
            raise Failure('lease_deadline') from None
        finally:
            if not frame.done():
                self.close()
            pump.join(1)


def _infer(pcm, recognizer, deadline):
    return recognizer.exchange(pcm, deadline)


class Session:
    """Report Result as recognized and Gap as missing before reading another part.

    authorize() must verify the original live invocation and return exactly True.
    Only confirmed transient local failures can reuse an already verified part.
    Opt into last_timing with timing=True. Read after polling, before next submit.
    exchange_ms contains child model and recognition time (including iteration).
    CPU time counts all child threads. Missing child replies have no child timings.
    total_ms excludes fetch before submit, controller polling and report latency.
    """
    def __init__(self, model_dir, verified_hashes, language=None, *, timing=False):
        _require(language in (None, 'he', 'en'), 'language')
        self._timing = timing is True
        self.last_timing = None
        self._recognizer = _Recognizer((model_dir, dict(verified_hashes), language, self._timing))
        self._decoders = _Decoders()
        self.pipeline = TranscriptionPipeline()
        self._decoded_samples = 0
        self.failed = False
        self._lock = Lock()

    def close(self):
        """Call on early stop, including a denied or unconfirmed report."""
        self._decoders.close()
        self._recognizer.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    @property
    def completed(self):
        return self.pipeline.completed

    @property
    def samples(self):
        return self.pipeline.samples

    @property
    def gaps(self):
        return self.pipeline.gaps

    def submit(self, chunks, *, lease_expires, authorize):
        _require(self._lock.acquire(False), 'busy')
        self.last_timing = None
        try:
            deadline = self.pipeline.lease_deadline(lease_expires)
            _require(callable(authorize), 'authorization')
            _remaining(deadline)
            return Pending(lambda: self._process(chunks, deadline, authorize), deadline)
        except BaseException:
            self.close()
            self._lock.release()
            raise

    def process(self, chunks, *, lease_expires, authorize):
        return self.submit(chunks, lease_expires=lease_expires, authorize=authorize).poll(MAX_LEASE_SECONDS)

    def _process(self, chunks, deadline, authorize):
        metrics = None
        if self._timing:
            started = perf_counter_ns()
            metrics = dict.fromkeys(_LOCAL_CLOCKS + _CHILD_CLOCKS + _CHILD_COUNTS, 0)
            self._recognizer.metrics = metrics
            check = authorize
            authorize = lambda: _measure(metrics, 'authorize', check)
        try:
            index = self.completed + len(self.gaps)
            _require(not self.failed and not self.pipeline.closed and not self._recognizer.closed, 'closed')
            self.failed = True
            authorize_assembly(chunks, authorize, deadline)
            try:
                data, part = _measure(metrics, 'assemble', _assemble, chunks, index, self.pipeline.total)
            except Failure:
                raise
            except Exception:
                raise Failure('transfer') from None
            pcm = None
            def attempt(limit):
                nonlocal pcm
                stage = 'decode'
                try:
                    if pcm is None:
                        pcm = _measure(metrics, 'decode', _decode, data, limit, self._decoders)
                        count = len(pcm) // 2
                        _require(abs(count*1000/RATE-(part.end_ms-part.start_ms)) <= 1, 'duration')
                        _require(self._decoded_samples + count <= RATE * MAX_SECONDS, 'duration')
                        self._decoded_samples += count
                    stage = 'recognition'
                    text = _measure(metrics, 'exchange', _infer, pcm, self._recognizer, limit)
                    return Attempt(text, len(pcm)//2)
                except Failure:
                    raise
                except Exception:
                    raise Failure(stage) from None

            result = self.pipeline.process(part, attempt, authorize=authorize, deadline=deadline, local=True)
            _require(not self._recognizer.closed, 'closed')
            self.failed = False
            return result
        finally:
            if self.failed or self.pipeline.closed:
                self._decoders.close()
                self._recognizer.close(abort=self.failed)
            if metrics is not None:
                self._recognizer.metrics = None
                metrics['total'] = perf_counter_ns() - started
                # Explicit numeric allowlist, no IDs, offsets or absolute times.
                self.last_timing = {key + '_ms': metrics[key] // 1_000_000
                                    for key in _LOCAL_CLOCKS + _CHILD_CLOCKS}
                self.last_timing.update({key: metrics[key] for key in _CHILD_COUNTS})
            self._lock.release()
