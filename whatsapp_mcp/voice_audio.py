"""Prepare independent audio blocks for a responder that listens directly."""
import os
from base64 import b64encode
from pathlib import Path
import subprocess

from voice_transcription import PCM, TranscriptionError, decoded_stream, pcm_parts


MAX_CLIP_BYTES = 500 * 1024
ENCODE_TIMEOUT_SECONDS = 30
# 137 s including the pause search at 24 kb/s leaves room for Ogg framing.
OPUS_BITRATE = 24000


def _encode(chunk):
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
    if not clip.startswith(b'OggS') or len(clip) > MAX_CLIP_BYTES:
        raise TranscriptionError('AUDIO_ENCODE_FAILED')
    return clip


def prepare(client, jid, mid):
    """Download once and return complete playable clips, in order, without recognition."""
    with decoded_stream(client, jid, mid) as (pcm, size):
        return tuple(_encode(chunk) for _, _, chunk in pcm_parts(pcm, size))


CHECK = dict(name='check_audio_playback',
             description='Return a short synthetic speech sample to check direct audio support. No WhatsApp access.',
             inputSchema=dict(type='object', properties={}, additionalProperties=False),
             annotations=dict(readOnlyHint=True))


def block(clip):
    return dict(type='audio', mimeType='audio/ogg', data=b64encode(clip).decode('ascii'))


def sample(arguments):
    if arguments != {}:
        raise ValueError('No sample arguments expected')
    return dict(content=[block(Path(__file__).with_name('audio_check.ogg').read_bytes())])
