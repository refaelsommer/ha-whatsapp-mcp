"""Stream one pre-authorized attachment over the account worker's private connection."""
from contextlib import closing
import errno
import hashlib
import http.client
import json
import os
import re
import tempfile
import time

from drive_jobs import MAX_DOCUMENT_BYTES


MAX_BYTES = 800 * 1024 * 1024
STREAM_SECONDS = 20 * 60
READ_BYTES = 256 * 1024


def private_file():
    return tempfile.TemporaryFile(buffering=0, dir='/data' if os.path.isdir('/data') else None)


class DownloadError(Exception):
    def __init__(self, code, **details):
        super().__init__(code)
        self.details = details


def download(client, jid, mid, file, kind, accepted_mimes, *, metadata=None, progress=None, original=False, on_connect=None):
    """Reject short, oversized and mismatched bodies before any decoder sees bytes."""
    limit = MAX_DOCUMENT_BYTES if original else MAX_BYTES
    request = dict(chat_jid=jid, message_id=mid)
    if original:
        request["original"] = True
    deadline = time.monotonic() + STREAM_SECONDS
    try:
        with closing(client.connection()) as conn:
            conn.timeout = STREAM_SECONDS
            conn.request('POST','/media-download',json.dumps(request),
                         headers={'Authorization':'Bearer '+client.token,'Content-Type':'application/json'})
            if on_connect:
                on_connect(conn.sock)
            with conn.getresponse() as response:
                if response.status != 200:
                    code = {429:kind+'_BUSY',404:'ATTACHMENT_UNAVAILABLE',422:kind+'_SOURCE_UNAVAILABLE'}
                    raise DownloadError(code.get(response.status,kind+'_DOWNLOAD_FAILED'),
                                        worker_status=response.status,limit_bytes=limit)
                mime = (response.getheader('X-Media-Type') or '').split(';')[0].strip().lower()
                if original and accepted_mimes is None:
                    # Opaque documents are never executed or rendered. Do not reflect arbitrary headers.
                    if len(mime) > 255 or not re.fullmatch(r'[a-z0-9.+-]+/[a-z0-9.+-]+', mime):
                        mime = 'application/octet-stream'
                elif mime not in accepted_mimes:
                    raise DownloadError(kind+'_FORMAT_UNSUPPORTED')
                if metadata is not None:
                    metadata['mime'] = mime
                length = response.getheader('Content-Length') or ''
                if not length.isdecimal() or len(length)>12 or int(length)==0:
                    raise DownloadError(kind+'_INVALID_LENGTH')
                size = int(length)
                if size > limit:
                    raise DownloadError(kind+'_TOO_LARGE',bytes=size,limit_bytes=limit)
                if progress:
                    progress(0, size)
                digest = hashlib.sha256()
                while file.tell() < size:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError
                    if conn.sock is not None:
                        conn.sock.settimeout(remaining)
                    chunk = response.read(min(READ_BYTES,size-file.tell()))
                    if not chunk:
                        raise DownloadError(kind+'_INCOMPLETE')
                    if file.write(chunk) != len(chunk):
                        raise DownloadError(kind+'_INCOMPLETE')
                    digest.update(chunk)
                    if progress:
                        progress(file.tell(), size)
                file.seek(0)
                return size, digest.hexdigest()
    except TimeoutError:
        raise DownloadError(kind+'_DOWNLOAD_TIMEOUT',timeout_seconds=STREAM_SECONDS) from None
    except OSError as exc:
        if exc.errno in (errno.ENOSPC,errno.EDQUOT):
            raise DownloadError(kind+'_STORAGE_FULL') from None
        raise DownloadError(kind+'_DOWNLOAD_FAILED') from None
    except http.client.HTTPException:
        raise DownloadError(kind+'_DOWNLOAD_FAILED') from None
