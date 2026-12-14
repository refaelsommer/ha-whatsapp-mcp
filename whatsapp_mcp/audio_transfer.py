"""Original audio for approved aliases. One private spool per reader, never a full JSON blob."""
import base64
import hashlib
import os
import threading
import time

from chat_payloads import result
from scoped_client import MAX_INLINE_AUDIO_BYTES
from voice_format import MIMES, TranscriptionError, inspect_audio
from worker_download import MAX_BYTES, DownloadError, download, private_file

PAGE_BYTES = 5 * 1024 * 1024
PAGE_FIELDS = dict(byte_offset=dict(type='integer', minimum=0, maximum=MAX_BYTES-1),
                   byte_limit=dict(type='integer', minimum=1, maximum=PAGE_BYTES, default=PAGE_BYTES))
IDLE_SECONDS = 120
WAIT_SECONDS = 8
capacity = threading.BoundedSemaphore(2)


def failure(code, **details):
    return result(dict(error_code=code, **details), True)


class AudioTransfer:
    def __init__(self):
        self.changed = threading.Condition()
        self.current = None

    def _drop(self, job):
        if self.current is job:
            self.current = None
            self.changed.notify_all()

    def _run(self, job, client, jid, mid):
        try:
            with private_file() as source:
                metadata = {}
                size, digest = download(client, jid, mid, source, 'AUDIO', MIMES, metadata=metadata)
                identity = dict(user=65534, group=65534, extra_groups=[]) if os.geteuid() == 0 else {}
                inspect_audio(source, metadata['mime'], identity)
                with self.changed:
                    job.update(source=source, size=size, digest=digest, mime=metadata['mime'])
                    self._serve(job)
                return
        except DownloadError as exc:
            error = failure(str(exc), **exc.details)
        except TranscriptionError as exc:
            error = failure(str(exc))
        except Exception:
            error = failure('AUDIO_DOWNLOAD_FAILED')
        finally:
            capacity.release()
        with self.changed:
            job['error'] = error
            self._serve(job)

    def _serve(self, job):
        job['expires'] = time.monotonic() + IDLE_SECONDS
        job['ready'].set()
        while self.current is job:
            left = job['expires'] - time.monotonic()
            if left <= 0:
                self._drop(job)
                return
            self.changed.wait(left)

    def read(self, worker, client, jid, mid, offset, limit, legacy):
        with self.changed:
            job = self.current
            if job and (job['worker'] is not worker or job['key'] != (jid, mid)):
                return failure('AUDIO_BUSY')
            if not job:
                if offset:
                    return failure('AUDIO_TRANSFER_EXPIRED')
                if not capacity.acquire(blocking=False):
                    return failure('AUDIO_BUSY')
                job = dict(worker=worker, key=(jid, mid), ready=threading.Event(), cursor=0)
                self.current = job
                try:
                    threading.Thread(target=self._run, args=(job, client, jid, mid), daemon=True).start()
                except RuntimeError:
                    capacity.release()
                    self._drop(job)
                    return failure('AUDIO_BUSY')
        if not job['ready'].wait(WAIT_SECONDS):
            return result(dict(error_code='AUDIO_PREPARING', state='processing', retry_after_seconds=3))
        with self.changed:
            if job is not self.current or time.monotonic() >= job['expires']:
                self._drop(job)
                return failure('AUDIO_TRANSFER_EXPIRED')
            if 'error' in job:
                self._drop(job)
                return job['error']
            if offset not in (job['cursor'], job.get('last')):
                return failure('AUDIO_OFFSET_INVALID')
            size = job['size']
            count = min(limit, size-offset)
            try:
                data = os.pread(job['source'].fileno(), count, offset)
            except OSError:
                data = b''
            if len(data) != count:
                self._drop(job)
                return failure('AUDIO_INCOMPLETE')
            end = offset + count
            meta = dict(mime_type=job['mime'], bytes=size, sha256=job['digest'])
            if end == size:
                self._drop(job)
            else:
                if end > job.get('high_water', 0):
                    job['high_water'] = end
                    job['expires'] = time.monotonic() + IDLE_SECONDS
                job.update(cursor=end, last=offset)
                meta['next_byte_offset'] = end
            return page_response(meta, data, offset, legacy)


def page_response(meta, data, offset, legacy=False):
    encoded = base64.b64encode(data).decode('ascii')
    if legacy and meta['bytes'] <= MAX_INLINE_AUDIO_BYTES:
        return result(dict(meta, base64=encoded))
    meta.update(byte_offset=offset, byte_count=len(data), complete=offset+len(data)==meta['bytes'],
                chunk_sha256=hashlib.sha256(data).hexdigest())
    reply = result(meta)
    reply['structuredContent'] = dict(meta, base64=encoded)
    return reply


PROBE_SIZES = (196608, 524288, 1048576, 2097152, PAGE_BYTES)
PROBE = dict(name='check_audio_transfer',
             description='Test one synthetic binary page without WhatsApp. Check structuredContent.base64 length and SHA-256 privately. No audio playback.',
             inputSchema=dict(type='object', additionalProperties=False, required=['byte_limit'],
                              properties=dict(byte_limit=dict(type='integer', enum=list(PROBE_SIZES)))),
             annotations=dict(readOnlyHint=True))


def supports_probe(catalog):
    routes = getattr(catalog, 'routes', None)
    return isinstance(routes, dict) and any(k.endswith('__get_approved_chat_media') for k in routes)


def probe(args):
    if (not isinstance(args, dict) or set(args) != {'byte_limit'}
            or type(args['byte_limit']) is not int or args['byte_limit'] not in PROBE_SIZES):
        raise ValueError('Invalid synthetic page size')
    size = args['byte_limit']
    data = hashlib.shake_256(b'approved-audio-page-v1').digest(size)
    return page_response(dict(bytes=size, mime_type='application/octet-stream',
                              sha256=hashlib.sha256(data).hexdigest()), data, 0)
