"""Unwired multi-file admission candidate. No network, files or permission writes.

Policy comes from trusted account configuration, never an MCP argument. Persist
the first accepted_at with a request before using this in a coordinator: retries
must reuse it and must not create a new deadline or replace an uncertain send.
"""
from dataclasses import asdict, dataclass
import hashlib
import json
import re

from media_controller import AdmittedMediaGrant, StandingMediaGrant
from media_ledger import TransferError, identifier


@dataclass(frozen=True, repr=False)
class MediaAdmissionPolicy:
    account: str
    approval: str
    recipients: tuple
    starts: int
    expires: int
    max_file_bytes: int
    max_active_jobs: int
    job_seconds: int
    caption_prefix: str = ''

    def __post_init__(self):
        identifier(self.account); identifier(self.approval)
        if (type(self.recipients) is not tuple or len(self.recipients) > 1000
                or (not self.recipients and self.approval != 'standing_documents_v1')
                or any(not isinstance(v, str) or not re.fullmatch(r'[0-9]+(?:-[0-9]+)?@(s\.whatsapp\.net|g\.us)', v) for v in self.recipients)
                or len(set(self.recipients)) != len(self.recipients)
                or type(self.starts) is not int or type(self.expires) is not int
                or not 0 <= self.starts < self.expires <= 253402300799
                or type(self.max_file_bytes) is not int or not 1 <= self.max_file_bytes <= 2_000_000_000
                or type(self.max_active_jobs) is not int or not 1 <= self.max_active_jobs <= 64
                or type(self.job_seconds) is not int or not 1 <= self.job_seconds <= AdmittedMediaGrant.MAX_SECONDS
                or not isinstance(self.caption_prefix, str) or len(self.caption_prefix.encode()) > 2048):
            raise TransferError('Invalid media admission policy')

    def fingerprint(self):
        value = asdict(self)
        value['recipients'] = sorted(value['recipients'])
        return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

    def admit(self, declaration, *, accepted_at, now, standing=False):
        fields = {'request_key', 'recipient', 'filename', 'mime_type', 'caption', 'size', 'sha256'}
        if type(declaration) is not dict or set(declaration) != fields:
            raise TransferError('Invalid media declaration')
        key = identifier(declaration['request_key'])
        # accepted_at and now are server values, absent from caller arguments.
        if (type(accepted_at) is not int or type(now) is not int
                or not self.starts <= accepted_at <= now < self.expires
                or now >= accepted_at+self.job_seconds):
            raise TransferError('Media admission inactive')
        if ((not standing and declaration['recipient'] not in self.recipients)
                or type(declaration['size']) is not int or not 0 < declaration['size'] <= self.max_file_bytes
                or not isinstance(declaration['caption'], str)
                or not declaration['caption'].startswith(self.caption_prefix)):
            raise TransferError('Media declaration outside approved scope')
        # Domain separation prevents changing lanes on a repeated request key.
        domain = 'standing-document-v1\n' if standing else ''
        approval = hashlib.sha256((domain+self.fingerprint()+'\n'+key).encode()).hexdigest()
        values = {k:v for k,v in declaration.items() if k != 'request_key'}
        grant = StandingMediaGrant if standing else AdmittedMediaGrant
        return grant(account=self.account, approval=approval, starts=accepted_at,
                     expires=min(self.expires, accepted_at+self.job_seconds), **values)
