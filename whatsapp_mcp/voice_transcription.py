"""Decode WhatsApp Ogg/Opus audio for the Home Assistant Whisper client."""
import base64
import subprocess
from threading import BoundedSemaphore

from transcript_cache import cached_transcript
from whisper_client import PCM, PCM_BYTES_PER_SECOND, TranscriptionError, recognize


MAX_CONCURRENT_DECODERS = 2
MAX_SECONDS = 300
DECODE_TIMEOUT_SECONDS = 30
capacity = BoundedSemaphore(MAX_CONCURRENT_DECODERS)


def transcribe(content, language):
    if not isinstance(content, list) or not all(isinstance(block, dict) for block in content):
        raise TranscriptionError('AUDIO_UNAVAILABLE')
    blocks = [block for block in content if block.get('type') == 'audio']
    if len(blocks) != 1:
        raise TranscriptionError('AUDIO_UNAVAILABLE')
    try:
        audio = base64.b64decode(blocks[0]['data'], validate=True)
    except (KeyError, TypeError, ValueError):
        raise TranscriptionError('AUDIO_UNAVAILABLE') from None
    if not audio.startswith(b'OggS'):
        raise TranscriptionError('UNSUPPORTED_AUDIO_FORMAT')
    if not capacity.acquire(blocking=False):
        raise TranscriptionError('TRANSCRIPTION_BUSY')
    try:
        try:
            decoded = subprocess.run(
                ['ffmpeg','-nostdin','-v','error','-xerror','-protocol_whitelist','pipe',
                 '-f','ogg','-i','pipe:0','-map','0:a:0','-t',str(MAX_SECONDS+1),
                 '-threads','1','-ar',str(PCM['rate']),'-ac',str(PCM['channels']),'-f','s16le','pipe:1'],
                input=audio,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=DECODE_TIMEOUT_SECONDS,check=True)
        except (OSError, subprocess.SubprocessError):
            raise TranscriptionError('AUDIO_DECODE_FAILED') from None
        pcm = decoded.stdout
        if not pcm or len(pcm) > MAX_SECONDS * PCM_BYTES_PER_SECOND:
            raise TranscriptionError('AUDIO_DURATION_UNSUPPORTED')
        return recognize(pcm,language)
    finally:
        capacity.release()
