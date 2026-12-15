"""Prepare independent audio blocks for a responder that listens directly."""
import os
from base64 import b64encode
from pathlib import Path
from hashlib import sha256
import json
import subprocess

from voice_transcription import PCM, PCM_BYTES_PER_SECOND, TranscriptionError, decoded_stream, pcm_parts, part_count


CHUNK_BYTES = 96 * 1024
WIDE_CHUNK_BYTES = 192 * 1024
LIMITS = (8192, 32768, 65536, CHUNK_BYTES, WIDE_CHUNK_BYTES)
LIMIT_SCHEMA = dict(type='integer',enum=list(LIMITS),default=CHUNK_BYTES)
MAX_CLIP_BYTES = 500 * 1024
ENCODE_TIMEOUT_SECONDS = 30
# 137 s including the pause search at 24 kb/s leaves room for Ogg framing.
OPUS_BITRATE = 24000


def _encode(chunk, *, max_bytes=MAX_CLIP_BYTES):
    identity = dict(user=65534, group=65534, extra_groups=[]) if os.geteuid() == 0 else {}
    try:
        clip = subprocess.check_output(
            ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-protocol_whitelist', 'pipe',
             '-max_alloc', '67108864', '-threads', '1', '-f', 's16le', '-ar', str(PCM['rate']),
             '-ac', str(PCM['channels']), '-i', 'pipe:0', '-map', '0:a:0', '-threads', '1',
             '-c:a', 'libopus', '-b:a', str(OPUS_BITRATE), '-vbr', 'off', '-f', 'ogg', 'pipe:1'],
            input=chunk, stderr=subprocess.DEVNULL, env={'PATH': os.environ['PATH']},
            cwd='/', timeout=ENCODE_TIMEOUT_SECONDS, **identity)
    except subprocess.TimeoutExpired:
        raise TranscriptionError('AUDIO_ENCODE_TIMEOUT') from None
    except (OSError, subprocess.SubprocessError):
        raise TranscriptionError('AUDIO_ENCODE_FAILED') from None
    if not clip.startswith(b'OggS') or len(clip) > max_bytes:
        raise TranscriptionError('AUDIO_ENCODE_FAILED')
    return clip


class PreparedClip(bytes):
    """Keep original sample boundaries even when a client cannot decode this clip."""
    def __new__(cls, data, start, end):
        clip = super().__new__(cls, data)
        clip.start_ms = start * 1000 // PCM_BYTES_PER_SECOND
        clip.end_ms = end * 1000 // PCM_BYTES_PER_SECOND
        return clip


# Default staged Dot reads use one bounded container through seven minutes.
NOTE_SECONDS = 300
DOT_NOTE_SECONDS = 420
EXTENDED_NOTE_BYTES = 1280 * 1024  # 24 kb/s plus container overhead.
NOTE_BYTES = 1024 * 1024  # 900 kB of CBR audio plus Ogg framing.


def prepare(client, jid, mid, *, download_progress=None, encoded=None, whole_short=False, extended_dot=False, video=False):
    """Keep one download. Only the default staged Dot route opts into whole notes."""
    with decoded_stream(client, jid, mid, direct=True, download_progress=download_progress, **({"video":True} if video else {})) as (pcm, size):
        if whole_short and size <= (DOT_NOTE_SECONDS if extended_dot else NOTE_SECONDS) * PCM_BYTES_PER_SECOND:
            samples = pcm.read(size)
            if len(samples) != size:
                raise TranscriptionError('AUDIO_DECODE_FAILED')
            limit = NOTE_BYTES if size <= NOTE_SECONDS * PCM_BYTES_PER_SECOND else EXTENDED_NOTE_BYTES
            clip = PreparedClip(_encode(samples, max_bytes=limit), 0, size)
            clip.extended_dot = size > NOTE_SECONDS * PCM_BYTES_PER_SECOND
            return (clip,)
        total = part_count(size)
        clips = []
        for start, end, samples in pcm_parts(pcm, size):
            clips.append(PreparedClip(_encode(samples), start, end))
            if encoded:
                encoded(len(clips),total)
        return tuple(clips)


# Decoded fixture at 16 kHz mono s16le. Keep identity and boundaries paired.
CHECK_SHA256 = 'dc1bb8ae4f3b7d5012220c7fc66115363bc33c555c16249015e16e73ca5dab81'
WIDE_CHECK_SHA256 = '2d6c573f05c293861d0af18856308c7fea3b775bcc79193fb2387128230bd2e5'
CHECK_PCM_BYTES = 1121540


CHECK = dict(name='check_audio_playback',
             description='Return a short synthetic speech sample to check direct audio support. Use byte_limit=196608 throughout for the wide fixture. No WhatsApp access.',
             inputSchema=dict(type='object', properties={'byte_offset':dict(type='integer',minimum=0),'byte_limit':LIMIT_SCHEMA}, additionalProperties=False),
             annotations=dict(readOnlyHint=True))


def chunk(clip, offset, limit=CHUNK_BYTES):
    """Split a complete container only for transport. Never decode individual fragments."""
    if type(limit) is not int or limit not in LIMITS or type(offset) is not int or not 0 <= offset < len(clip) or offset % LIMITS[0]:
        raise TranscriptionError('AUDIO_PART_UNAVAILABLE')
    data = clip[offset:offset+limit]
    end = offset + len(data)
    result = dict(mime_type='audio/ogg', byte_offset=offset, byte_count=len(data),
                  part_bytes=len(clip), part_sha256=sha256(clip).hexdigest(),
                  chunk_sha256=sha256(data).hexdigest(), part_complete=end == len(clip),
                  audio_base64=b64encode(data).decode('ascii'))
    if isinstance(clip, PreparedClip):
        result.update(part_start_ms=clip.start_ms, part_end_ms=clip.end_ms)
    if end < len(clip):
        result['next_byte_offset'] = end
    return result


def response(value):
    # Never put the encoded recording in model-visible text or diagnostic traces.
    metadata = {k:v for k,v in value.items() if k != 'audio_base64'}
    return dict(structuredContent=value, content=[dict(type='text', text=json.dumps(metadata))])


def sample(arguments):
    if not isinstance(arguments,dict) or arguments.keys() - {'byte_offset','byte_limit'}:
        raise ValueError('Invalid sample arguments')
    try:
        wide = arguments.get('byte_limit') == WIDE_CHUNK_BYTES
        filename = 'audio_check_wide.ogg' if wide else 'audio_check.ogg'
        raw = Path(__file__).with_name(filename).read_bytes()
        if sha256(raw).hexdigest() != (WIDE_CHECK_SHA256 if wide else CHECK_SHA256):
            raise ValueError('Audio fixture changed')
        data = chunk(PreparedClip(raw, 0, CHECK_PCM_BYTES), arguments.get('byte_offset',0),
                     arguments.get('byte_limit',CHUNK_BYTES))
    except TranscriptionError:
        raise ValueError('Invalid sample offset') from None
    return response(dict(data,part=0,parts=1))
