"""Decode bounded visual samples of an authorized native WhatsApp video."""
import base64
from contextlib import closing
import hashlib
import http.client
import json
import math
import os
import subprocess
import tempfile
import threading
import time

from chat_payloads import result

MAX_BYTES = 64 * 1024 * 1024
INLINE_BYTES = 1024 * 1024
capacity = threading.BoundedSemaphore(1)


def _decode(file, args, deadline):
    file.seek(0)
    # Only the open, seekable attachment descriptor is available to the demuxer.
    identity = dict(user=65534, group=65534, extra_groups=[]) if os.geteuid() == 0 else {}
    return subprocess.run(args, stdin=file, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          env={'PATH': os.environ['PATH']}, cwd='/', check=True,
                          timeout=max(0.05, deadline-time.monotonic()), **identity).stdout


def _sample(file, size, digest):
    deadline = time.monotonic() + 15
    source = ['-v','error','-max_alloc','67108864','-protocol_whitelist','fd',
              '-f','mov','-fd','0','-i','fd:']
    duration = float(_decode(file, ['ffprobe', *source, '-show_entries','format=duration',
                                    '-of','default=nw=1:nk=1'], deadline))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('Invalid video duration')
    small = size <= INLINE_BYTES
    budget = 300000 if small else 1100000
    samples, offsets = [], []
    for part in (0, .2, .4, .6, .8, .95):
        offset = round(duration * part, 3)
        if offsets and offset - offsets[-1] < .15:
            continue
        jpeg = _decode(file, ['ffmpeg','-nostdin','-threads','1','-ss',str(offset), *source,
                              '-map','0:v:0','-an','-frames:v','1','-threads','1',
                              '-vf','scale=960:960:force_original_aspect_ratio=decrease',
                              '-q:v','5','-f','image2pipe','-c:v','mjpeg','pipe:1'], deadline)
        if not jpeg or len(jpeg) > budget:
            continue
        if not jpeg.startswith(b'\xff\xd8') or not jpeg.endswith(b'\xff\xd9'):
            raise ValueError('Invalid frame')
        budget -= len(jpeg)
        offsets.append(offset)
        samples.append(dict(type='image',mimeType='image/jpeg',data=base64.b64encode(jpeg).decode()))
    if not samples:
        raise ValueError('No frames')
    reply = result(dict(bytes=size,sha256=digest,frames=len(samples),sample_seconds=offsets,
                        duration_seconds=duration,original_included=small,visual_samples_only=True))
    reply['content'].extend(samples)
    if small:
        file.seek(0)
        resource = dict(uri='media://video/'+digest,mimeType='video/mp4',blob=base64.b64encode(file.read()).decode())
        reply['content'].append(dict(type='resource',resource=resource))
    return reply


def fetch_video(client, jid, mid):
    """Use the worker's private binary transport, never a model-supplied URL."""
    if not capacity.acquire(blocking=False):
        return result(dict(error_code='VIDEO_BUSY'),True)
    try:
        with tempfile.TemporaryFile() as file:
            with closing(client.connection()) as conn:
                conn.request('POST','/media-download',json.dumps(dict(chat_jid=jid,message_id=mid)),
                             headers={'Authorization':'Bearer '+client.token,'Content-Type':'application/json'})
                with conn.getresponse() as response:
                    if response.status != 200:
                        code = {429:'VIDEO_BUSY',404:'ATTACHMENT_UNAVAILABLE',422:'VIDEO_SOURCE_UNAVAILABLE'}
                        return result(dict(error_code=code.get(response.status,'VIDEO_DOWNLOAD_FAILED')),True)
                    mime = (response.getheader('X-Media-Type') or '').split(';')[0].strip().lower()
                    if mime != 'video/mp4':
                        return result(dict(error_code='VIDEO_FORMAT_UNSUPPORTED'),True)
                    length = response.getheader('Content-Length') or ''
                    if not length.isdecimal() or len(length)>12 or int(length)==0:
                        return result(dict(error_code='VIDEO_INVALID_LENGTH'),True)
                    size = int(length)
                    if size > MAX_BYTES:
                        return result(dict(error_code='VIDEO_TOO_LARGE',bytes=size),True)
                    digest = hashlib.sha256()
                    while file.tell() < size:
                        chunk = response.read(min(256*1024,size-file.tell()))
                        if not chunk:
                            return result(dict(error_code='VIDEO_INCOMPLETE'),True)
                        file.write(chunk)
                        digest.update(chunk)
            try:
                return _sample(file, size, digest.hexdigest())
            except (ValueError, OSError, subprocess.SubprocessError):
                return result(dict(error_code='VIDEO_DECODE_FAILED',bytes=size),True)
    except (OSError, http.client.HTTPException):
        return result(dict(error_code='VIDEO_DOWNLOAD_FAILED'),True)
    finally:
        capacity.release()
