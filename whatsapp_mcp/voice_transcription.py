"""Local WhatsApp Ogg/Opus transcription via Home Assistant's Whisper app."""
import base64
import binascii
import json
import socket
import subprocess
import time
from contextlib import closing
from weakref import WeakValueDictionary
from threading import BoundedSemaphore, Lock


class TranscriptionError(Exception):
    pass


# Limit concurrent decoder buffers and Whisper work on the HA host.
capacity = BoundedSemaphore(2)
PCM = dict(rate=16000, width=2, channels=1)
MAX_SECONDS = 300


CACHE_SECONDS = 4 * 60 * 60
_cache_locks = WeakValueDictionary()
_cache_guard = Lock()


def cached_transcript(accounts, key, compute):
    # Serialize matching misses only. Other recordings can decode independently.
    with _cache_guard:
        lock = _cache_locks.get(key)
        if lock is None:
            lock = _cache_locks[key] = Lock()
    with lock:
        now = int(time.time())
        with closing(accounts.connect()) as db, db:
            db.execute('DELETE FROM voice_transcripts WHERE expires <= ?', (now,))
            row = db.execute(
                'SELECT result FROM voice_transcripts WHERE generation=? AND chat=? AND message=? AND language=?',
                key).fetchone()
        if row:
            return json.loads(row[0])
        value = compute()
        with closing(accounts.connect()) as db, db:
            db.execute(
                'INSERT OR REPLACE INTO voice_transcripts(generation,chat,message,language,expires,result) '
                'SELECT ?,?,?,?,?,? WHERE EXISTS (SELECT 1 FROM accounts WHERE request_key=?)',
                (*key, int(time.time()) + CACHE_SECONDS, json.dumps(value), key[0]))
        return value


def transcribe(content, language):
    blocks = [block for block in content if block.get('type') == 'audio']
    if len(blocks) != 1:
        raise TranscriptionError('AUDIO_UNAVAILABLE')
    try:
        audio = base64.b64decode(blocks[0]['data'], validate=True)
    except (KeyError, TypeError, binascii.Error):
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
                 '-threads','1','-ar','16000','-ac','1','-f','s16le','pipe:1'],
                input=audio,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=30,check=True)
        except (OSError, subprocess.SubprocessError):
            raise TranscriptionError('AUDIO_DECODE_FAILED') from None
        pcm = decoded.stdout
        if not pcm or len(pcm) > MAX_SECONDS * 32000:
            raise TranscriptionError('AUDIO_DURATION_UNSUPPORTED')
        return recognize(pcm,language)
    finally:
        capacity.release()


def recognize(pcm, language):
    def send(sock, kind, fields, payload=b''):
        header = dict(type=kind, data=fields, payload_length=len(payload))
        sock.sendall(json.dumps(header).encode()+b'\n'+payload)

    try:
        with socket.create_connection(('core-whisper',10300),timeout=5) as sock:
            # A multilingual model on HA CPU may take longer than the recording.
            sock.settimeout(600)
            send(sock,'transcribe',{'language':language} if language != 'auto' else {})
            send(sock,'audio-start',PCM)
            for offset in range(0,len(pcm),32000):
                send(sock,'audio-chunk',PCM,pcm[offset:offset+32000])
            send(sock,'audio-stop',{})
            with sock.makefile('rb') as reader:
                for _ in range(512):
                    line = reader.readline(65537)
                    if not line or len(line)>65536:
                        break
                    event = json.loads(line)
                    size = event.get('data_length',0)
                    if type(size) is not int or not 0<=size<=262144 or event.get('payload_length',0):
                        break
                    data = event.get('data',{})
                    if size:
                        data.update(json.loads(reader.read(size)))
                    if event['type']=='error':
                        raise TranscriptionError('WHISPER_FAILED')
                    if event['type']=='transcript':
                        text = data.get('text')
                        if not isinstance(text,str) or not text.strip():
                            raise TranscriptionError('NO_SPEECH_RECOGNIZED')
                        return dict(transcript=text.strip(),language=data.get('language') or language)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        raise TranscriptionError('WHISPER_UNAVAILABLE') from None
    raise TranscriptionError('WHISPER_RESPONSE_UNAVAILABLE')
