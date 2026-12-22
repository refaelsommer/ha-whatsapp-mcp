"""Offline approved-upload controller. Provider is injected; no live adapter.

One immutable exact-file grant binds an account-specific controller. execute is
for a background worker, not a long-running MCP handler. No credentials or file
paths are accepted from tool callers. Each PayloadPool enforces its own process-local quota.
"""
from dataclasses import dataclass, asdict
import hashlib
import json
import math
import re
import time
from typing import ClassVar

from media_ledger import TransferError, identifier
from media_payload import PayloadLost


DOCUMENT_MIME = {'zip': 'application/zip', 'pdf': 'application/pdf', 'txt': 'text/plain', 'csv': 'text/csv', 'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation'}


def valid_display_filename(name, mime):
    if not isinstance(name, str) or name in ('.', '..'):
        return False
    if re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', name):
        return True
    extension = name.rpartition('.')[2].lower()
    return (extension in DOCUMENT_MIME and mime == DOCUMENT_MIME[extension]
            and re.fullmatch(r'[A-Za-z0-9_.() -]{1,128}', name) is not None)


@dataclass(frozen=True, repr=False)
class MediaGrant:
    MAX_SECONDS: ClassVar[int] = 3600
    RECIPIENT: ClassVar = re.compile(r'[0-9]+(?:-[0-9]+)?@(s\.whatsapp\.net|g\.us)')
    account: str
    approval: str
    recipient: str
    filename: str
    mime_type: str
    caption: str
    size: int
    sha256: str
    starts: int
    expires: int

    def __post_init__(self):
        identifier(self.account); identifier(self.approval)
        if (not isinstance(self.recipient, str) or not self.RECIPIENT.fullmatch(self.recipient)
                or not valid_display_filename(self.filename, self.mime_type)
                or not isinstance(self.mime_type, str) or not re.fullmatch(r'[a-z0-9.+-]+/[a-z0-9.+-]+', self.mime_type)
                or not isinstance(self.caption, str) or len(self.caption.encode()) > 2048
                or type(self.size) is not int or not 0 <= self.size <= 2_000_000_000
                or not isinstance(self.sha256, str) or not re.fullmatch(r'[a-f0-9]{64}', self.sha256)
                or type(self.starts) is not int or type(self.expires) is not int
                or not 0 < self.expires - self.starts <= self.MAX_SECONDS):
            raise TransferError('Invalid media grant')

    def fingerprint(self):
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True, separators=(',', ':')).encode()).hexdigest()


@dataclass(frozen=True, repr=False)
class AdmittedMediaGrant(MediaGrant):
    """Trusted v2 admission only; not a caller-selectable grant field."""
    MAX_SECONDS: ClassVar[int] = 86400


class StandingMediaGrant(AdmittedMediaGrant):
    """An exact approved-chat target supplied by the privileged registry only."""
    RECIPIENT = re.compile(r'(?:[0-9]+(?:-[0-9]+)?@g\.us|[0-9]+@(?:s\.whatsapp\.net|lid))')


class MediaController:
    def __init__(self, grant, ledger, payloads, provider, clock=time.time):
        self.grant, self.ledger, self.payloads, self.provider = grant, ledger, payloads, provider
        self.clock, self.fingerprint = clock, grant.fingerprint()

    @property
    def account(self):
        return self.grant.account

    def pending(self):
        return self.ledger.pending(self.account, self.fingerprint)

    def _active(self):
        if not self.grant.starts <= self.clock() < self.grant.expires:
            raise TransferError('Media grant inactive')

    def status(self, job):
        g = self.grant
        status = self.ledger.bound_status(g.account, job, self.fingerprint)
        if status['state'] in ('expired', 'cancelled', 'interrupted', 'succeeded', 'unknown_outcome'):
            self.payloads.release(g.account, job)
        return status

    def begin(self, request_key):
        self._active(); g = self.grant
        status = self.ledger.begin(g.account, request_key, self.fingerprint, g.size, g.sha256, g.expires, single_use=True, max_seconds=g.MAX_SECONDS)
        if status['state'] == 'receiving':
            try:
                self.payloads.begin(g.account, status['job'], g.size, g.sha256,
                                    max(1, math.floor(g.expires - self.clock())), max_seconds=g.MAX_SECONDS)
            except Exception:
                self.ledger.cancel(g.account, status['job'])
                raise TransferError('Payload allocation unavailable') from None
        return status

    def upload(self, job, offset, data, sha256):
        self._active()
        if self.status(job)['state'] not in ('receiving', 'verified'):
            raise TransferError('Transfer cannot receive data')
        try:
            return self.payloads.upload(self.grant.account, job, offset, data, sha256)
        except PayloadLost:
            self.ledger.cancel(self.grant.account, job)
            raise TransferError('Payload lost; transfer cancelled') from None

    def commit(self, job):
        self._active(); status = self.status(job)
        if status['state'] != 'receiving': return status
        try:
            self.payloads.commit(self.grant.account, job)
        except PayloadLost:
            self.ledger.cancel(self.grant.account, job)
            raise TransferError('Payload lost; transfer cancelled') from None
        self.ledger.verified(self.grant.account, job, self.grant.size, self.grant.sha256)
        return self.status(job)

    def cancel(self, job):
        self.status(job)
        result = self.ledger.cancel(self.grant.account, job)
        if result['state'] != 'dispatching': self.payloads.release(self.grant.account, job)
        return result

    def execute(self, job, should_stop=lambda: False):
        g = self.grant
        status = self.status(job)
        if status['state'] != 'verified': return status
        try:
            self._active()
            if self.provider.preflight(g) is not True:
                raise TransferError('Provider authorization denied')
            self._active()
            if not self.payloads.status(g.account, job)['ready']:
                raise TransferError('Payload unavailable')
        except Exception:
            # Another worker may have claimed/completed this same job while
            # preflight was running and already released its payload.
            current = self.status(job)
            if current['state'] != 'verified': return current
            self.cancel(job)
            raise TransferError('Media dispatch preflight failed') from None
        if should_stop(): return self.status(job)
        bind_identity = getattr(self.provider, 'requires_dispatch_identity', False)
        if not self.ledger.claim(g.account, job, self.fingerprint, bind_dispatch_identity=bind_identity): return self.status(job)
        try:
            def read_chunk(offset, limit):
                return self.payloads.download(g.account, job, offset, limit)
            # Provider must enforce its current recipient policy too and return
            # a verified receipt for this exact dispatch, never infer success.
            receipt = self.provider.send(g, read_chunk)
            identifier(receipt)
            if bind_identity and receipt != self.ledger.dispatch_identity(g.account, job, self.fingerprint):
                raise TransferError('Provider dispatch receipt mismatch')
            return self.ledger.finish(g.account, job, receipt)
        except Exception:
            return self.ledger.finish(g.account, job)
        finally:
            self.payloads.release(g.account, job)
