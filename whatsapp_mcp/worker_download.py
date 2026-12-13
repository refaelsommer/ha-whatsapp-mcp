"""Stream one pre-authorized attachment over the account worker's private connection."""
from contextlib import closing
import errno
import hashlib
import http.client
import json
import os
import tempfile
import time


MAX_BYTES = 800 * 1024 * 1024
STREAM_SECONDS = 20 * 60
READ_BYTES = 256 * 1024


def private_file():
    return tempfile.TemporaryFile(buffering=0, dir='/data' if os.path.isdir('/data') else None)


class DownloadError(Exception):
    def __init__(self, code, **details):
        super().__init__(code)
        self.details = details


def download(client, jid, mid, file, kind, accepted_mimes, *, metadata=None, progress=None):
    """Reject short, oversized and mismatched bodies before any decoder sees bytes."""
    deadline = time.monotonic() + STREAM_SECONDS
    try:
        with closing(client.connection()) as conn:
            conn.timeout = STREAM_SECONDS
            conn.request('POST','/media-download',json.dumps(dict(chat_jid=jid,message_id=mid)),
                         headers={'Authorization':'Bearer '+client.token,'Content-Type':'application/json'})
            with conn.getresponse() as response:
                if response.status != 200:
                    code = {429:kind+'_BUSY',404:'ATTACHMENT_UNAVAILABLE',422:kind+'_SOURCE_UNAVAILABLE'}
                    raise DownloadError(code.get(response.status,kind+'_DOWNLOAD_FAILED'),
                                        worker_status=response.status,limit_bytes=MAX_BYTES)
                mime = (response.getheader('X-Media-Type') or '').split(';')[0].strip().lower()
                if mime not in accepted_mimes:
                    raise DownloadError(kind+'_FORMAT_UNSUPPORTED')
                if metadata is not None:
                    metadata['mime'] = mime
                length = response.getheader('Content-Length') or ''
                if not length.isdecimal() or len(length)>12 or int(length)==0:
                    raise DownloadError(kind+'_INVALID_LENGTH')
                size = int(length)
                if size > MAX_BYTES:
                    raise DownloadError(kind+'_TOO_LARGE',bytes=size,limit_bytes=MAX_BYTES)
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
