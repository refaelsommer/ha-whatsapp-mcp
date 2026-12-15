"""Extract speech audio from an authorized private MP4. No paths or external inputs."""
from contextlib import contextmanager
import json
import math
import os
import subprocess

from voice_format import CODECS, MAX_ALLOC, PROBE_SECONDS, TranscriptionError, container
from whisper_client import PCM, PCM_BYTES_PER_SECOND
from worker_download import MAX_BYTES, private_file

MAX_SECONDS = 45 * 60
MAX_AUDIO_BYTES = 9 * 1024 * 1024  # 24 kb/s CBR plus Ogg overhead for 45 minutes
DECODE_SECONDS = 120
ENCODE_SECONDS = 120
OPUS_BITRATE = 24000
_MOV = ['-protocol_whitelist', 'fd', '-max_alloc', str(MAX_ALLOC), '-max_streams', '16',
        '-threads', '1', '-f', 'mov', '-fd', '0', '-i', 'fd:']
_PCM = ['-f', 's16le', '-ar', str(PCM['rate']), '-ac', '1']


def _run(args, source, output, timeout):
    source.seek(0)
    identity = dict(user=65534, group=65534, extra_groups=[]) if os.geteuid() == 0 else {}
    return subprocess.run(args, stdin=source, stdout=output, stderr=subprocess.DEVNULL,
                          cwd='/', env={'PATH': os.environ['PATH']}, check=True,
                          timeout=timeout, **identity).stdout


def _seconds(row):
    seconds = float(row['duration'])
    if not math.isfinite(seconds) or not 0 < seconds <= MAX_SECONDS:
        raise TranscriptionError('AUDIO_DURATION_UNSUPPORTED')
    return seconds


def _probe(source):
    if source.seek(0, os.SEEK_END) > MAX_BYTES:
        raise TranscriptionError('VIDEO_AUDIO_FAILED')
    source.seek(0)
    if container(os.pread(source.fileno(), 16, 0)) != 'mov':
        raise TranscriptionError('VIDEO_AUDIO_FAILED')
    raw = _run(['ffprobe', '-v', 'error', '-show_entries',
                'format=duration:stream=codec_type,codec_name,duration,sample_rate:stream_disposition=attached_pic',
                '-of', 'json', *_MOV], source, subprocess.PIPE, PROBE_SECONDS)
    info = json.loads(raw)
    audio = [s for s in info['streams'] if s['codec_type'] == 'audio']
    video = [s for s in info['streams'] if s['codec_type'] == 'video'
             and not s['disposition']['attached_pic']]
    if not video:
        raise TranscriptionError('VIDEO_AUDIO_FAILED')
    if not audio:
        raise TranscriptionError('NO_AUDIO_STREAM')
    if len(audio) != 1 or audio[0]['codec_name'] not in CODECS['mov']:
        raise TranscriptionError('VIDEO_AUDIO_FAILED')
    _seconds(info['format'])
    for stream in video:
        if 'duration' in stream:
            _seconds(stream)
    return audio[0]


@contextmanager
def _write(output):
    """Discard partially decoded or encoded audio, including on timeout."""
    try:
        output.seek(0)
        output.truncate()
        try:
            yield
        except BaseException:
            output.seek(0)
            output.truncate()
            raise
        output.seek(0)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        raise TranscriptionError('VIDEO_AUDIO_FAILED') from None


def decode_pcm(source, pcm):
    """Return decoded byte count and rewind the private 16 kHz mono PCM spool."""
    with _write(pcm):
        track = _probe(source)
        seconds = _seconds(track) if 'duration' in track else None
        # Count actual samples even for a forged timeline. Decode one extra second
        # so an overlong track cannot silently succeed as a truncated recording.
        limit = MAX_SECONDS + 1
        _run(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', *_MOV,
              '-map', '0:a:0', '-vn', '-sn', '-dn', '-threads', '1',
              '-af', 'asetpts=N/SR/TB', '-t', str(limit),
              '-fs', str(limit * PCM_BYTES_PER_SECOND), *_PCM, 'pipe:1'],
             source, pcm, DECODE_SECONDS)
        size = pcm.tell()
        if not size:
            raise TranscriptionError('VIDEO_AUDIO_FAILED')
        # MP4 can mark the last AAC frame partially used. Remove only its
        # declared end padding, never arbitrary samples beyond the duration cap.
        if track['codec_name'] == 'aac' and seconds is not None:
            expected = round(seconds * PCM['rate']) * PCM['width']
            rate = int(track['sample_rate'])
            if rate >= 8000 and 0 < size - expected <= math.ceil(1024 * PCM['rate'] / rate) * PCM['width']:
                size = pcm.truncate(expected)
        if not 0 < size <= MAX_SECONDS * PCM_BYTES_PER_SECOND:
            raise TranscriptionError('AUDIO_DURATION_UNSUPPORTED')
        return size


def extract(source, output):
    """Write only Ogg Opus to an empty seekable private file. Return duration in ms."""
    with _write(output):
        with private_file() as pcm:
            size = decode_pcm(source, pcm)
            _run(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-protocol_whitelist', 'pipe',
                  '-max_alloc', str(MAX_ALLOC), '-threads', '1', *_PCM, '-i', 'pipe:0',
                  '-threads', '1', '-c:a', 'libopus', '-b:a', str(OPUS_BITRATE), '-vbr', 'off',
                  '-fs', str(MAX_AUDIO_BYTES), '-f', 'ogg', 'pipe:1'], pcm, output, ENCODE_SECONDS)
        if not 0 < output.tell() < MAX_AUDIO_BYTES:
            raise TranscriptionError('VIDEO_AUDIO_FAILED')
        return math.ceil(size * 1000 / PCM_BYTES_PER_SECOND)
