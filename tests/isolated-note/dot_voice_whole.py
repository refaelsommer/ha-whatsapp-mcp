"""One whole Ogg/Opus note in an attested, disposable offline Dot process.

The parent verifies the executable, dependencies, absolute paths and source
grant before entry, enforces a hard timeout and rechecks authorization and
receipt order before using the result. No session, transport, or retry here.
"""
from hashlib import sha256
import os
import subprocess
from time import perf_counter_ns

import dot_voice_worker as worker
from voice_pipeline import Failure, MAX_LEASE_SECONDS, Result, remaining, require


MAX_SECONDS = 420
MAX_BYTES = 1280 * 1024
MAX_RESULT_BYTES = 64 * 1024
PCM_BYTES_PER_SECOND = worker.RATE * 2


def _one_stream(data):
    """Reject chained/multiplexed, incomplete and trailing streams before decode."""
    require(data.startswith(b'OggS\x00\x02') and data[26:37] == b'\x01\x13OpusHead\x01'
            and data[37:38] in (b'\x01', b'\x02') and data[46:47] == b'\x00', 'format')
    serial = data[14:18]
    offset = sequence = 0
    while offset < len(data):
        header = data[offset:offset + 27]
        require(len(header) == 27 and header[:5] == b'OggS\x00' and header[14:18] == serial
                and int.from_bytes(header[18:22], 'little') == sequence, 'format')
        flags = header[5]
        require(sequence == 0 or flags in (0, 1, 4, 5), 'format')
        sizes = data[offset + 27:offset + 27 + header[26]]
        offset += 27 + header[26] + sum(sizes)
        require(offset <= len(data) and bool(flags & 4) == (offset == len(data)), 'format')
        sequence += 1


def _decode(data, ffmpeg, deadline):
    _one_stream(data)
    # Bound output bytes, not timestamps. A timestamp jump must not stop the
    # decoder early. Leave one extra second for detecting overlong input.
    limit = MAX_SECONDS + 1
    command = [ffmpeg, '-nostdin', '-v', 'error', '-xerror', '-protocol_whitelist', 'pipe',
               '-max_alloc', '67108864', '-threads', '1', '-max_streams', '1',
               '-codec_whitelist', 'opus', '-err_detect', 'explode', '-f', 'ogg', '-i', 'pipe:0',
               '-map', '0:a:0', '-ar', str(worker.RATE), '-ac', '1',
               '-fs', str(limit * PCM_BYTES_PER_SECOND), '-f', 's16le', 'pipe:1']
    try:
        return subprocess.run(command, input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              cwd='/', env={}, check=True,
                              timeout=min(worker.DECODE_TIMEOUT, remaining(deadline))).stdout
    except subprocess.TimeoutExpired:
        remaining(deadline)
        raise Failure('decode_timeout') from None


def _run(stage, operation, deadline, timings, *args):
    remaining(deadline)
    started = perf_counter_ns()
    try:
        value = operation(*args)
    except Failure:
        raise
    except Exception:
        raise Failure(stage) from None
    finally:
        if timings is not None:
            timings[stage + '_ms'] = (perf_counter_ns() - started) // 1_000_000
    remaining(deadline)
    return value


def warm_model(model_dir, model_hashes, deadline, timings):
    """Load once inside this job's sealed child, independently of any media."""
    require(type(deadline) in (int, float) and remaining(deadline) <= MAX_LEASE_SECONDS,
            'lease_deadline')
    model = _run('model', worker._load_model, deadline, timings, model_dir, model_hashes)
    require(model is not None, 'model')
    return model


def recognize(data: bytes, *, digest: str, duration_ms: int, model_dir, model_hashes,
              ffmpeg: str, deadline: float, language='auto', timings=None, warmed=None) -> Result:
    """Verify one complete note. Deadline is monotonic, net of cleanup reserve.

    Only the disposable child may supply its own local warm_model result.
    The cold path still validates input and decodes before loading the model.
    """
    require(type(deadline) in (int, float) and remaining(deadline) <= MAX_LEASE_SECONDS,
            'lease_deadline')
    require(type(data) is bytes and 0 < len(data) <= MAX_BYTES, 'size')
    require(type(digest) is str and sha256(data).hexdigest() == digest, 'integrity')
    require(type(duration_ms) is int and 0 < duration_ms <= MAX_SECONDS * 1000, 'duration')
    require(duration_ms > 300000 or len(data) <= 1024 * 1024, 'size')
    require(language in ('auto', 'en', 'he'), 'language')
    require(type(ffmpeg) is str and os.path.isabs(ffmpeg), 'decoder_path')

    pcm = _run('decode', _decode, deadline, timings, data, ffmpeg, deadline)
    samples = len(pcm) // 2
    require(0 < len(pcm) <= MAX_SECONDS * PCM_BYTES_PER_SECOND and len(pcm) % 2 == 0
            and abs(samples * 1000 - duration_ms * worker.RATE) <= worker.RATE, 'duration')
    model = warmed if warmed is not None else warm_model(model_dir, model_hashes, deadline, timings)
    text = _run('recognition', worker._recognize, deadline, timings, model, pcm,
                None if language == 'auto' else language)
    require(type(text) is str and text.strip(), 'no_speech')
    require(len(text.encode('utf-8')) <= MAX_RESULT_BYTES, 'result_size')
    remaining(deadline)
    return Result(0, 1, digest, samples, text)
