"""Wyoming protocol client for the local Whisper service."""
import json
import socket


class TranscriptionError(Exception):
    pass


PCM = dict(rate=16000, width=2, channels=1)
PCM_BYTES_PER_SECOND = PCM['rate'] * PCM['width'] * PCM['channels']
WHISPER_ADDRESS = ('core-whisper', 10300)
CONNECT_TIMEOUT_SECONDS = 10
RESPONSE_TIMEOUT_SECONDS = 1200
MAX_RESPONSE_EVENTS = 512
MAX_HEADER_BYTES = 65536
MAX_DATA_BYTES = 262144


def recognize(pcm, language):
    def send(sock, kind, fields, payload=b''):
        header = dict(type=kind, data=fields, payload_length=len(payload))
        sock.sendall(json.dumps(header).encode()+b'\n'+payload)

    try:
        with socket.create_connection(WHISPER_ADDRESS,timeout=CONNECT_TIMEOUT_SECONDS) as sock:
            # A multilingual model on HA CPU may take longer than the recording.
            sock.settimeout(RESPONSE_TIMEOUT_SECONDS)
            send(sock,'transcribe',{'language':language} if language != 'auto' else {})
            send(sock,'audio-start',PCM)
            for offset in range(0,len(pcm),PCM_BYTES_PER_SECOND):
                send(sock,'audio-chunk',PCM,pcm[offset:offset+PCM_BYTES_PER_SECOND])
            send(sock,'audio-stop',{})
            with sock.makefile('rb') as reader:
                for _ in range(MAX_RESPONSE_EVENTS):
                    line = reader.readline(MAX_HEADER_BYTES + 1)
                    if not line.endswith(b'\n') or len(line) > MAX_HEADER_BYTES:
                        break
                    event = json.loads(line)
                    size = event.get('data_length',0)
                    if type(size) is not int or not 0<=size<=MAX_DATA_BYTES or event.get('payload_length',0):
                        break
                    data = event.get('data',{})
                    if size:
                        body = reader.read(size)
                        if len(body) != size:
                            break
                        data.update(json.loads(body))
                    if event['type']=='error':
                        raise TranscriptionError('WHISPER_FAILED')
                    if event['type']=='transcript':
                        text = data.get('text')
                        if not isinstance(text,str) or not text.strip():
                            raise TranscriptionError('NO_SPEECH_RECOGNIZED')
                        return dict(transcript=text.strip(),language=data.get('language') or language)
    except TimeoutError:
        raise TranscriptionError('WHISPER_TIMEOUT') from None
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        raise TranscriptionError('WHISPER_UNAVAILABLE') from None
    raise TranscriptionError('WHISPER_RESPONSE_UNAVAILABLE')
