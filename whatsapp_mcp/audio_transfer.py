"""Original files or MP4-derived audio for approved aliases. One active transfer per reader."""
import base64
import hashlib
import os
import secrets
import socket
import threading
import time

from chat_payloads import result
from transfer_progress import cancellation_result, MAX_CANCELLED
from scoped_client import MAX_INLINE_AUDIO_BYTES
import video_audio
from voice_format import MIMES, TranscriptionError, inspect_audio
from drive_jobs import MAX_DOCUMENT_BYTES
from worker_download import READ_BYTES, DownloadError, download, private_file

FILE_WINDOW = 3
PAGE_BYTES = 5 * 1024 * 1024
PAGE_FIELDS = dict(byte_offset=dict(type='integer', minimum=0, maximum=MAX_DOCUMENT_BYTES-1),
                   byte_limit=dict(type='integer', minimum=1, maximum=PAGE_BYTES, default=PAGE_BYTES))
IDLE_SECONDS = 120
WAIT_SECONDS = 8
capacity = threading.BoundedSemaphore(2)


def failure(code, **details):
    reasons = {
        'AUDIO_TRANSFER_EXPIRED': 'Transfer expired. Discard incomplete bytes and verify access before a new read.',
        'TRANSFER_NOT_ACTIVE': 'No matching active transfer. Verify the original source and private key. Do not restart.',
        'FILE_WINDOW_INVALID': 'Unexpected or duplicate page. Discard partial output and check the current batch.',
        'AUDIO_BUSY': 'Transfer capacity is occupied. Preserve the existing job.',
        'AUDIO_OFFSET_INVALID': 'Use the last verified next_byte_offset on the same attachment.',
        'ATTACHMENT_UNAVAILABLE': 'The attachment is unavailable. Verify the exact source and visibility.',
    }
    suffixes = {
        'TOO_LARGE': 'Attachment exceeds the reported byte limit. No partial file is available.',
        'STORAGE_FULL': 'Insufficient temporary storage. Check available worker and server space.',
        'DOWNLOAD_TIMEOUT': 'Worker transfer exceeded its time limit. Discard incomplete bytes.',
        'INVALID_LENGTH': 'Original file length was missing, empty or invalid.',
        'SOURCE_UNAVAILABLE': 'The worker could not retrieve the source. Check availability and size.',
        'INCOMPLETE': 'Transfer ended early. Discard incomplete bytes.',
    }
    reason = reasons.get(code) or suffixes.get(code.partition('_')[2], 'Attachment transfer stopped. Check the error code, source and current permissions.')
    return result(dict(error_code=code, reason=reason, **details), True)


def extract_track(client, jid, mid, output, **options):
    with private_file() as source:
        download(client, jid, mid, source, 'VIDEO', {'video/mp4'}, **options)
        duration = video_audio.extract(source, output)
    size = output.seek(0, os.SEEK_END)
    if not 0 < size <= video_audio.MAX_AUDIO_BYTES:
        raise TranscriptionError('VIDEO_AUDIO_FAILED')
    output.seek(0)
    digest = hashlib.sha256()
    for chunk in iter(lambda: output.read(READ_BYTES), b''):
        digest.update(chunk)
    return dict(bytes=size, sha256=digest.hexdigest(), mime_type='audio/ogg',
                source_kind='video', duration_ms=duration)


class AudioTransfer:
    def __init__(self, progress=None, account=None, generation=None):
        self.progress = progress
        self.account = account
        self.generation = generation
        self.changed = threading.Condition()
        self.current = None
        self.stopped = {}

    def cancel_requested(self, worker, jid, mid, owner):
        with self.changed:
            job = self.current
            if (not owner or not job or job['worker'] is not worker or job['key'][:2] != (jid, mid)
                    or job['owner'] != owner or not self.cancel(job['transfer'], by_bot=True)):
                return failure('TRANSFER_NOT_ACTIVE')
            return cancellation_result(by_bot=True)

    def cancel(self, transfer, *, by_bot=False):
        with self.changed:
            job = self.current
            if not job or job['transfer'] != transfer or 'error' in job:
                return False
            job['by_bot'] = by_bot
            job['cancelled'].set()
            # Interrupt only this worker request, even while awaiting its headers.
            stream = job.pop('connection', None)
            if stream is not None:
                try:
                    stream.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            if by_bot:
                self.observe(transfer, 'cancelled')
            self.stopped[job['key'],job['owner']] = (time.monotonic() + IDLE_SECONDS, by_bot)
            if len(self.stopped) > MAX_CANCELLED:
                del self.stopped[next(iter(self.stopped))]
            self._drop(job, finished=True)
            job['ready'].set()
            return True

    def cancellation(self, key, owner):
        with self.changed:
            now = time.monotonic()
            while self.stopped and self.stopped[next(iter(self.stopped))][0] <= now:
                del self.stopped[next(iter(self.stopped))]
            stopped = self.stopped.get((key,owner))
            return cancellation_result(by_bot=stopped[1]) if stopped else None

    def observe(self, key, phase, current=None, total=None):
        if self.progress is not None:
            self.progress.update(self.account, 'download', key, phase, current, total,
                                 cancel=lambda: self.cancel(key))

    def deny_page(self, transfer):
        with self.changed:
            job = self.current
            if job and job['transfer'] == transfer:
                self._drop(job)
            else:
                self.observe(transfer, 'failed')

    def _drop(self, job, *, finished=False):
        if job and self.current is job:
            if not finished:
                self.observe(job['transfer'], 'failed')
            self.current = None
            # Published only after decoding. All pread calls hold this same lock.
            source = job.pop('source', None)
            if source is not None:
                source.close()
            self.changed.notify_all()

    def _run(self, job, client, jid, mid, mode):
        try:
            with private_file() as source:
                def report(current, total):
                    if job['cancelled'].is_set():
                        raise DownloadError('AUDIO_INCOMPLETE')
                    self.observe(job['transfer'], 'preparing', current, total)
                def connected(stream):
                    with self.changed:
                        if job['cancelled'].is_set():
                            raise DownloadError('AUDIO_INCOMPLETE')
                        job['connection'] = stream
                options = dict(progress=report, on_connect=connected) if self.progress is not None else {}
                if mode == 'file':
                    metadata = {}
                    size, digest = download(client, jid, mid, source, 'FILE', None, metadata=metadata, original=True, **options)
                    meta = dict(bytes=size, sha256=digest, mime_type=metadata['mime'], source_kind='file')
                elif mode == 'video':
                    size, digest = download(client, jid, mid, source, 'VIDEO', {'video/mp4'}, original=True, **options)
                    meta = dict(bytes=size, sha256=digest, mime_type='video/mp4', source_kind='video')
                elif mode == 'video_audio':
                    meta = extract_track(client, jid, mid, source, **options)
                else:
                    metadata = {}
                    size, digest = download(client, jid, mid, source, 'AUDIO', MIMES, metadata=metadata, original=True, **options)
                    identity = dict(user=65534, group=65534, extra_groups=[]) if os.geteuid() == 0 else {}
                    inspect_audio(source, metadata['mime'], identity)
                    meta = dict(bytes=size, sha256=digest, mime_type=metadata['mime'])
                with self.changed:
                    if job['cancelled'].is_set():
                        return
                    job.pop('connection', None)
                    job.update(source=source, meta=meta)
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
            if job['cancelled'].is_set():
                return
            self.observe(job['transfer'], 'failed')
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

    def release_page(self, window_id, offset, allowed):
        """Count only pages that passed the final visibility and grant checks."""
        with self.changed:
            job = self.current
            if not job or job.get('window_id') != window_id or offset not in job['reserved']:
                return False
            if not allowed or time.monotonic() >= job['expires']:
                self._drop(job)
                return False
            size = job['meta']['bytes']
            limit = job['limit']
            job['reserved'].remove(offset)
            job['pending'].remove(offset)
            job['cursor'] += min(limit, size-offset)
            job['expires'] = time.monotonic() + IDLE_SECONDS
            self.observe(job['transfer'], 'reading', job['cursor'], size)
            if job['cursor'] == size:
                self.observe(job['transfer'], 'complete')
                self._drop(job, finished=True)
            elif not job['pending']:
                start = job['cursor']
                job['pending'] = set(range(start, min(size, start + FILE_WINDOW*limit), limit))
            return True

    def read(self, worker, client, jid, mid, offset, limit, legacy, *, mode="audio", observations=None,
             parallel=False, window_id=None, owner=None):
        key = (jid, mid, mode)
        with self.changed:
            stopped = self.cancellation(key, owner)
            if stopped:
                return stopped
            job = self.current
            if job and (job['worker'] is not worker or job['key'] != key or job['owner'] != owner):
                return failure('AUDIO_BUSY')
            if job and (parallel != ('window_id' in job) or
                        parallel and (limit != job['limit'] or offset and window_id != job['window_id'])):
                return failure('AUDIO_BUSY')
            if not job:
                if offset:
                    return failure('AUDIO_TRANSFER_EXPIRED')
                if not capacity.acquire(blocking=False):
                    return failure('AUDIO_BUSY')
                job = dict(worker=worker, key=key, owner=owner, ready=threading.Event(), cancelled=threading.Event(), cursor=0)
                if parallel:
                    job.update(window_id=secrets.token_hex(16), pending={0}, reserved=set(), limit=limit)
                job['transfer'] = (self.generation, object())
                self.observe(job['transfer'], 'preparing')
                self.current = job
                try:
                    threading.Thread(target=self._run, args=(job, client, jid, mid, mode), daemon=True).start()
                except RuntimeError:
                    capacity.release()
                    self._drop(job)
                    return failure('AUDIO_BUSY')
        if not job['ready'].wait(WAIT_SECONDS):
            return result(dict(error_code='AUDIO_PREPARING', state='processing', retry_after_seconds=3))
        with self.changed:
            if job['cancelled'].is_set():
                return cancellation_result(by_bot=job['by_bot'])
            if job is not self.current or time.monotonic() >= job['expires']:
                self._drop(job)
                return failure('AUDIO_TRANSFER_EXPIRED')
            if 'error' in job:
                self._drop(job)
                return job['error']
            if parallel:
                if offset not in job['pending'] or offset in job['reserved']:
                    return failure('FILE_WINDOW_INVALID')
            elif offset not in (job['cursor'], job.get('last')):
                return failure('AUDIO_OFFSET_INVALID')
            size = job['meta']['bytes']
            count = min(limit, size-offset)
            try:
                data = os.pread(job['source'].fileno(), count, offset)
            except OSError:
                data = b''
            if len(data) != count:
                self._drop(job)
                return failure('AUDIO_INCOMPLETE')
            end = offset + count
            meta = job['meta'].copy()
            if parallel:
                job['reserved'].add(offset)
                meta.update(window_id=job['window_id'], window_pages=FILE_WINDOW)
                if end < size:
                    meta['next_byte_offset'] = end
                return page_response(meta, data, offset)
            if end == size:
                self._drop(job, finished=True)
            else:
                if end > job.get('high_water', 0):
                    job['high_water'] = end
                    job['expires'] = time.monotonic() + IDLE_SECONDS
                job.update(cursor=end, last=offset)
                meta['next_byte_offset'] = end
            response = page_response(meta, data, offset, legacy)
            if observations is not None:
                observations.append((job['transfer'], end, size))
            return response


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
