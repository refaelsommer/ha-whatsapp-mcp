"""Select a fixed demuxer and verify a single audio stream on a private descriptor."""
import json
import os
import subprocess

from whisper_client import TranscriptionError


PROBE_SECONDS = 15
MAX_ALLOC = 64 * 1024 * 1024
TYPES = {
    'ogg': ('audio/ogg', 'audio/opus', 'application/ogg', 'audio/x-ogg', 'audio/oga'),
    'mov': ('audio/mp4', 'audio/m4a', 'audio/x-m4a', 'audio/mp4a-latm', 'audio/3gpp',
            'audio/3gpp2', 'video/mp4', 'application/mp4', 'audio/x-mp4'),
    'mp3': ('audio/mpeg', 'audio/mp3', 'audio/x-mp3', 'audio/mpga', 'audio/x-mpeg'),
    'aac': ('audio/aac', 'audio/x-aac', 'audio/aacp', 'audio/adts'),
    'wav': ('audio/wav', 'audio/wave', 'audio/x-wav', 'audio/vnd.wave'),
    'flac': ('audio/flac', 'audio/x-flac'),
    'matroska': ('audio/webm', 'audio/x-matroska', 'video/webm'),
    'amr': ('audio/amr', 'audio/amr-wb'),
}
GENERIC = {'', 'application/octet-stream', 'binary/octet-stream', 'audio/octet-stream'}
MIMES = GENERIC.union(*TYPES.values())
CODECS = {
    'ogg': {'opus', 'vorbis', 'flac'},
    'mov': {'aac', 'alac', 'amr_nb', 'amr_wb', 'opus', 'mp3'},
    'mp3': {'mp3'}, 'aac': {'aac'},
    'wav': {'pcm_s16le', 'pcm_s24le', 'pcm_s32le', 'pcm_u8', 'pcm_f32le', 'pcm_alaw', 'pcm_mulaw'},
    'flac': {'flac'}, 'matroska': {'opus', 'vorbis'}, 'amr': {'amr_nb', 'amr_wb'},
}


def container(header):
    if header.startswith(b'OggS'):
        return 'ogg'
    if header[4:8] == b'ftyp':
        return 'mov'
    if header.startswith(b'RIFF') and header[8:12] == b'WAVE':
        return 'wav'
    if header.startswith(b'fLaC'):
        return 'flac'
    if header.startswith(b'\x1a\x45\xdf\xa3'):
        return 'matroska'
    if header.startswith((b'#!AMR\n', b'#!AMR-WB\n')):
        return 'amr'
    if header.startswith(b'ID3'):
        return 'mp3'
    if len(header) >= 2 and header[0] == 255:
        if header[1] & 0xf6 == 0xf0:
            return 'aac'
        if header[1] & 0xe6 == 0xe2:
            return 'mp3'
    return 'unknown'


def trace(mime, fmt, codec):
    # Both format and codec are fixed labels. Never log headers, paths or ffprobe text.
    label = 'missing' if not mime else 'generic' if mime in GENERIC else mime if mime in MIMES else 'other'
    print(json.dumps(dict(event='voice_format', declared=label, container=fmt, codec=codec)),flush=True)


def inspect_audio(source, mime, identity):
    fmt = container(source.read(16))
    source.seek(0)
    if fmt not in CODECS:
        trace(mime, fmt, 'unchecked')
        raise TranscriptionError('AUDIO_CONTAINER_UNSUPPORTED')
    # Only a seekable inherited descriptor can be read. No filename, URL or playlist.
    options = ['-protocol_whitelist','fd','-max_alloc',str(MAX_ALLOC),'-max_streams','2',
               '-threads','1','-f',fmt,'-i','fd:']
    try:
        raw = subprocess.check_output(
            ['ffprobe','-v','error','-show_entries','stream=codec_type,codec_name','-of','json', *options],
            stdin=source, stderr=subprocess.DEVNULL, env={'PATH':os.environ['PATH']},
            cwd='/', timeout=PROBE_SECONDS, **identity)
        streams = json.loads(raw)['streams']
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        trace(mime, fmt, 'probe_failed')
        raise TranscriptionError('AUDIO_PROBE_FAILED') from None
    finally:
        source.seek(0)
    if len(streams) != 1 or streams[0].get('codec_type') != 'audio':
        trace(mime, fmt, 'not_single_audio')
        raise TranscriptionError('AUDIO_SINGLE_STREAM_REQUIRED')
    codec = streams[0].get('codec_name')
    if codec not in CODECS[fmt]:
        trace(mime, fmt, 'unsupported')
        raise TranscriptionError('AUDIO_CODEC_UNSUPPORTED')
    trace(mime, fmt, codec)
    return options
