"""Unshipped bounded, descriptor-only payload store. No network or permission API.

Caller must authorize every operation and bind account/job IDs server-side.
Payload loss on process exit is intentional; a durable metadata ledger must mark
unfinished jobs interrupted and dispatched sends unknown rather than resend.
"""
import hashlib
import hmac
import re
import shutil
import tempfile
import threading
import time
from media_reservation import reserve_payload


class PayloadError(ValueError):
    pass


class PayloadLost(PayloadError):
    """Terminal payload loss: callers must reconcile their durable job state."""


class PayloadPool:
    MAX_DOCUMENT = 2_000_000_000
    MAX_CHUNK = 256 * 1024

    def __init__(self, directory, quota, reserve=64 * 1024 * 1024, clock=time.monotonic, *, reserve_storage=False):
        if type(quota) is not int or not 0 < quota <= 2 * self.MAX_DOCUMENT:
            raise PayloadError('Invalid payload quota')
        if type(reserve) is not int or reserve < 0:
            raise PayloadError('Invalid storage reserve')
        if type(reserve_storage) is not bool:
            raise PayloadError('Invalid reservation mode')
        self.reserve_storage = reserve_storage
        self.directory, self.quota, self.reserve = directory, quota, reserve
        self.clock, self.lock, self.jobs = clock, threading.RLock(), {}

    def _sweep(self):
        for key, job in list(self.jobs.items()):
            if self.clock() >= job['expires']:
                job['file'].close()
                del self.jobs[key]

    def _job(self, account, job_id):
        self._sweep()
        job = self.jobs.get((account, job_id))
        if job is None:
            raise PayloadError('Payload unavailable')
        return job

    def begin(self, account, job_id, size, sha256, ttl, *, max_seconds=3600):
        if any(not isinstance(v, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', v)
               for v in (account, job_id)):
            raise PayloadError('Invalid payload binding')
        if (type(size) is not int or not 0 <= size <= self.MAX_DOCUMENT
                or not isinstance(sha256, str) or not re.fullmatch(r'[a-f0-9]{64}', sha256)
                or type(max_seconds) is not int or max_seconds not in (3600, 86400)
                or type(ttl) is not int or not 1 <= ttl <= max_seconds):
            raise PayloadError('Invalid payload declaration')
        with self.lock:
            self._sweep()
            key = (account, job_id)
            if key in self.jobs:
                job = self.jobs[key]
                if (job['size'], job['sha']) != (size, sha256):
                    raise PayloadError('Conflicting payload declaration')
                return self.status(account, job_id)  # Never extend expiry on retry.
            if len(self.jobs) >= 64 or sum(j['size'] for j in self.jobs.values()) + size > self.quota:
                raise PayloadError('Payload capacity unavailable')
            pending = 0 if self.reserve_storage else sum(j['size'] - j['received'] for j in self.jobs.values())
            if shutil.disk_usage(self.directory).free < self.reserve + pending + size:
                raise PayloadError('Payload capacity unavailable')
            stream = tempfile.TemporaryFile(mode='w+b', dir=self.directory)
            if self.reserve_storage:
                try:
                    reserve_payload(stream, size)
                    # Recheck after allocation; another process may have won
                    # admission concurrently. Closing rolls back our blocks.
                    if shutil.disk_usage(self.directory).free < self.reserve:
                        raise OSError()
                except OSError:
                    stream.close()
                    raise PayloadError('Payload reservation unavailable') from None
            self.jobs[key] = dict(file=stream, size=size, sha=sha256, received=0,
                                  digest=hashlib.sha256(), ready=False,
                                  expires=self.clock() + ttl)
            return self.status(account, job_id)

    def upload(self, account, job_id, offset, data, sha256):
        if (type(offset) is not int or offset < 0 or not isinstance(data, bytes)
                or not 0 < len(data) <= self.MAX_CHUNK
                or not isinstance(sha256, str)
                or not hmac.compare_digest(hashlib.sha256(data).hexdigest(), sha256)):
            raise PayloadError('Invalid payload chunk')
        with self.lock:
            job = self._job(account, job_id)
            end = offset + len(data)
            if end <= job['received']:
                if self._read_exact(account, job_id, job, offset, len(data)) != data:
                    raise PayloadError('Conflicting payload retry')
                return self.status(account, job_id)
            if job['ready'] or offset != job['received'] or end > job['size']:
                raise PayloadError('Invalid payload offset or size')
            job['file'].seek(offset)
            try:
                # V2 has already reserved this extent; v1 needs new space for
                # the chunk. Neither mode can reserve space for unrelated apps.
                required = self.reserve + (0 if self.reserve_storage else len(data))
                if shutil.disk_usage(self.directory).free < required:
                    raise OSError()
                written = job['file'].write(data)
                job['file'].flush()
                if written != len(data):
                    raise OSError()
            except OSError:
                self.release(account, job_id)
                raise PayloadLost('Payload storage failed') from None
            job['digest'].update(data)
            job['received'] = end
            return self.status(account, job_id)

    def _read_exact(self, account, job_id, job, offset, length):
        # Called under the pool lock. A truncated/unreadable private spool is
        # terminal payload loss, not a valid empty chunk or retry conflict.
        try:
            job['file'].seek(offset)
            data = job['file'].read(length)
            if len(data) != length:
                raise OSError()
            return data
        except OSError:
            self.release(account, job_id)
            raise PayloadLost('Payload storage failed') from None

    def commit(self, account, job_id):
        with self.lock:
            job = self._job(account, job_id)
            if job['received'] != job['size']:
                raise PayloadError('Payload incomplete')
            if not hmac.compare_digest(job['digest'].hexdigest(), job['sha']):
                self.release(account, job_id)
                raise PayloadLost('Payload integrity failed')
            job['ready'] = True
            return self.status(account, job_id)

    def download(self, account, job_id, offset, limit=MAX_CHUNK):
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= self.MAX_CHUNK:
            raise PayloadError('Invalid payload range')
        with self.lock:
            job = self._job(account, job_id)
            if not job['ready'] or offset > job['size']:
                raise PayloadError('Payload not ready or range unavailable')
            data = self._read_exact(account, job_id, job, offset, min(limit, job['size'] - offset))
            return dict(data=data, sha256=hashlib.sha256(data).hexdigest(),
                        next_offset=offset + len(data), eof=offset + len(data) == job['size'])

    def status(self, account, job_id):
        with self.lock:
            job = self._job(account, job_id)
            return dict(received=job['received'], size=job['size'], ready=job['ready'])

    def release(self, account, job_id):
        with self.lock:
            job = self.jobs.pop((account, job_id), None)
            if job:
                job['file'].close()

    def sweep(self):
        with self.lock:
            self._sweep()

    def close(self):
        with self.lock:
            for job in self.jobs.values():
                job['file'].close()
            self.jobs.clear()
