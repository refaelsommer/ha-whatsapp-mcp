"""Decode authorized Ogg voice notes in a private spool, then recognize bounded chunks."""
import base64
from contextlib import contextmanager
import errno
import os
import subprocess
from threading import BoundedSemaphore
from time import monotonic

from transcript_cache import cached_transcript
from voice_pipeline import Attempt, Failure, Gap, Part, TranscriptionPipeline
from whisper_client import (CONNECT_TIMEOUT_SECONDS, PCM, PCM_BYTES_PER_SECOND, RESPONSE_TIMEOUT_SECONDS,
                            TranscriptionError, recognize)
from worker_download import DownloadError, download, private_file


MAX_CONCURRENT_DECODERS = 2
MAX_SECONDS = 45 * 60
DECODE_TIMEOUT_SECONDS = 60
PROGRESS_PARTS = 20
MIN_PART_SECONDS = 15
PAUSE_SCAN_SECONDS = 2
PAUSE_FRAME_BYTES = PCM_BYTES_PER_SECOND // 20  # 50 ms of signed 16-bit mono audio
capacity = BoundedSemaphore(MAX_CONCURRENT_DECODERS)


@contextmanager
def _slot():
    if not capacity.acquire(blocking=False):
        raise TranscriptionError('TRANSCRIPTION_BUSY')
    try:
        yield
    except OSError as exc:
        if exc.errno in (errno.ENOSPC, errno.EDQUOT):
            raise TranscriptionError('AUDIO_STORAGE_FULL') from None
        raise TranscriptionError('AUDIO_DECODE_FAILED') from None
    finally:
        capacity.release()


def _decode(source, pcm, *, mime=None, max_seconds=None):
    if mime is None and source.read(4) != b'OggS':
        raise TranscriptionError('UNSUPPORTED_AUDIO_FORMAT')
    source.seek(0)
    identity = dict(user=65534, group=65534, extra_groups=[]) if os.geteuid() == 0 else {}
    try:
        if mime is not None:
            from voice_format import inspect_audio
            options = inspect_audio(source, mime, identity)
        else:
            options = ['-protocol_whitelist','pipe','-max_alloc','67108864','-threads','1','-f','ogg','-i','pipe:0']
        # Whole notes are measured by decoded samples. Do not cut at an input
        # timestamp discontinuity and accidentally return an incomplete note.
        limit = MAX_SECONDS if max_seconds is None else min(max_seconds, MAX_SECONDS)
        time_limit = ['-t', str(limit + 1)] if max_seconds is None else []
        subprocess.run(
            ['ffmpeg','-nostdin','-v','error','-xerror',*options,'-map','0:a:0',
             *time_limit,'-fs',str((limit+1)*PCM_BYTES_PER_SECOND),
             '-threads','1','-ar',str(PCM['rate']),'-ac',str(PCM['channels']),'-f','s16le','pipe:1'],
            stdin=source, stdout=pcm, stderr=subprocess.DEVNULL, env={'PATH': os.environ['PATH']},
            cwd='/', timeout=DECODE_TIMEOUT_SECONDS, check=True, **identity)
    except subprocess.TimeoutExpired:
        raise TranscriptionError('AUDIO_DECODE_TIMEOUT') from None
    except (OSError, subprocess.SubprocessError):
        raise TranscriptionError('AUDIO_DECODE_FAILED') from None
    size = pcm.tell()
    if not size or size > limit * PCM_BYTES_PER_SECOND:
        raise TranscriptionError('AUDIO_DURATION_UNSUPPORTED')
    pcm.seek(0)
    return size


def _boundary(pcm, end):
    """Prefer a pause near each split. Keep every sample in exactly one chunk."""
    start = pcm.tell()
    pcm.seek(end - PAUSE_SCAN_SECONDS * PCM_BYTES_PER_SECOND)
    window = pcm.read(PAUSE_SCAN_SECONDS * PCM_BYTES_PER_SECOND)
    pcm.seek(start)
    for offset in range(len(window), 0, -PAUSE_FRAME_BYTES):
        samples = memoryview(window)[offset - PAUSE_FRAME_BYTES:offset].cast('h')
        if max(map(abs, samples)) < 256:
            return end - len(window) + offset
    return end


def part_count(size):
    return max(1, min(PROGRESS_PARTS, size // (MIN_PART_SECONDS * PCM_BYTES_PER_SECOND)))


def pcm_parts(pcm, size):
    """Divide a bounded PCM file at sample boundaries near regular pauses."""
    parts = part_count(size)
    for index in range(1, parts + 1):
        start = pcm.tell()
        end = size if index == parts else _boundary(pcm, (size // PCM['width'] * index // parts) * PCM['width'])
        chunk = pcm.read(end - start)
        if not chunk or pcm.tell() != end:
            raise TranscriptionError('AUDIO_DECODE_FAILED')
        yield start, end, chunk


def _recognize(pcm, size, language, progress, *, authorize=lambda: True):
    """Use the shared ordered pipeline. Never retry a Wyoming request after an error."""
    pipeline = TranscriptionPipeline()
    total = part_count(size)
    texts = []
    unrecognized = []
    detected = language
    for index, (start, end, chunk) in enumerate(pcm_parts(pcm, size)):
        start_ms = start * 1000 // PCM_BYTES_PER_SECOND
        end_ms = max(start_ms + 1, end * 1000 // PCM_BYTES_PER_SECOND)
        part = Part(index, total, start_ms, end_ms, '')
        response = None

        def attempt(deadline):
            nonlocal response
            try:
                response = recognize(chunk, language)
            except TranscriptionError as exc:
                if str(exc) == 'NO_SPEECH_RECOGNIZED':
                    raise Failure('no_speech') from None
                raise
            return Attempt(response['transcript'], len(chunk) // PCM['width'], response.get('language') or language)

        try:
            result = pipeline.process(part, attempt, authorize=authorize, allow_silence=total > 1,
                                      deadline=monotonic() + CONNECT_TIMEOUT_SECONDS + RESPONSE_TIMEOUT_SECONDS)
        except Failure as exc:
            error = {'no_speech':'NO_SPEECH_RECOGNIZED', 'authorization':'READ_NOT_GRANTED',
                     'lease_deadline':'WHISPER_TIMEOUT'}.get(str(exc), 'WHISPER_FAILED')
            raise TranscriptionError(error) from None
        if isinstance(result, Gap):
            unrecognized.append([start_ms / 1000, end_ms / 1000])
        else:
            if not texts:
                detected = result.language or language
            texts.append(result.text)
        if progress and (end < size or texts):
            progress(pipeline.progress.percent)
        if total == 1 and texts:
            return response
    if not texts:
        raise TranscriptionError('NO_SPEECH_RECOGNIZED')
    result = dict(transcript='\n\n'.join(texts), language=detected)
    if unrecognized:
        result['unrecognized_ranges_seconds'] = unrecognized
    return result


@contextmanager
def decoded_source(client, jid, mid, *, direct, download_progress=None, max_seconds=None):
    """Hold the one authorized download and its bounded PCM under the same decoder slot."""
    with _slot(), private_file() as pcm:
        with private_file() as source:
            try:
                from voice_format import MIMES, trace
                metadata = {}
                types = MIMES if direct else {'audio/ogg', 'audio/opus', 'application/ogg'}
                download(client, jid, mid, source, 'AUDIO', types, metadata=metadata, progress=download_progress)
            except DownloadError as exc:
                code = str(exc)
                if direct and code == 'AUDIO_FORMAT_UNSUPPORTED':
                    trace('other','unchecked','unchecked')
                if code == 'AUDIO_SOURCE_UNAVAILABLE':
                    code = 'AUDIO_SOURCE_UNAVAILABLE_AT_WORKER'
                raise TranscriptionError(code) from None
            size = _decode(source, pcm, mime=metadata["mime"] if direct else None, max_seconds=max_seconds)
            yield source, pcm, size


@contextmanager
def decoded_stream(client, jid, mid, *, direct=False, download_progress=None):
    """Release the source file before ordinary part encoding or recognition."""
    with decoded_source(client, jid, mid, direct=direct, download_progress=download_progress) as (source, pcm, size):
        source.close()
        yield pcm, size


def transcribe_stream(client, jid, mid, language, progress=None, *, authorize=lambda: True):
    with decoded_stream(client, jid, mid) as (pcm, size):
        return _recognize(pcm, size, language, progress, authorize=authorize)


def transcribe(content, language, progress=None):
    """Decode an already supplied audio block with the same checks as the private stream."""
    if not isinstance(content, list) or not all(isinstance(block, dict) for block in content):
        raise TranscriptionError('AUDIO_UNAVAILABLE')
    blocks = [block for block in content if block.get('type') == 'audio']
    if len(blocks) != 1:
        raise TranscriptionError('AUDIO_UNAVAILABLE')
    try:
        audio = base64.b64decode(blocks[0]['data'], validate=True)
    except (KeyError, TypeError, ValueError):
        raise TranscriptionError('AUDIO_UNAVAILABLE') from None
    with _slot(), private_file() as pcm:
        with private_file() as source:
            if source.write(audio) != len(audio):
                raise TranscriptionError('AUDIO_INCOMPLETE')
            source.seek(0)
            size = _decode(source, pcm)
        return _recognize(pcm, size, language, progress)
