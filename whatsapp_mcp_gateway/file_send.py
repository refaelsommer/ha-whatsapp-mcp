"""Background URL document sends using the existing account sender and ledger.

No file bytes or signed URLs are stored in this gateway. The account server
enforces its existing recipient permissions and 2,000,000,000-byte document cap.
"""
import hashlib
import json
import re
import threading
from urllib.parse import urlsplit

from send_ledger import SendLedger, identifier
from upstream import ReadTransport, UpstreamError


class FileTransport(ReadTransport):
    MAX_REQUEST = 16384
    ARGUMENTS = {'send_media': {'recipient', 'kind', 'source_url', 'file_name',
                              'caption', 'mime_type', 'data', 'path'}}
    TOOLS = frozenset(ARGUMENTS)

    def __init__(self, url, token, ca_pem):
        super().__init__(url, token, ca_pem)
        # This is private HA-to-account traffic, not a long cloud tool call.
        self._timeout = 3600

    def send(self, arguments):
        result = self.call('send_media', arguments)
        if (result.get('chat_jid') != arguments['recipient']
                or result.get('from_me') is not True):
            raise UpstreamError('File receipt mismatch')
        try:return identifier(result['id'])
        except Exception:raise UpstreamError('File receipt unavailable') from None


class FileService:
    def __init__(self, bindings=None, directory='/data/file-send-jobs'):
        self.bindings = dict(bindings or {})
        self.ledger = SendLedger(directory) if self.bindings else None
        self._lock = threading.RLock()
        self._active = {}
        self._closing = False

    def catalog(self, account):
        if account not in self.bindings or self._closing:return []
        string = lambda maximum: {'type': 'string', 'minLength': 1, 'maxLength': maximum}
        return [
            {'name': 'send_file', 'description':
             'Send a document up to 2000000000 bytes from a direct public HTTPS URL. '
             'Returns a background job immediately. Reuse the SAME request_key and '
             'arguments after a lost response. Poll file_send_status. Never resend '
             'unknown_outcome with a new key. Existing recipient permissions apply. '
             'The gateway stores no file bytes; temporary account upload storage is removed.',
             'inputSchema': {'type': 'object', 'additionalProperties': False,
                 'required': ['request_key', 'recipient', 'source_url', 'file_name'],
                 'properties': {'request_key': string(128),
                     'recipient': {'type': 'string', 'enum': sorted(self.bindings[account][0])},
                     'source_url': string(4096), 'file_name': string(255),
                     'caption': {'type': 'string', 'maxLength': 4096},
                     'mime_type': string(128)}},
             'annotations': {'readOnlyHint': False, 'destructiveHint': False,
                             'idempotentHint': True, 'openWorldHint': True}},
            {'name': 'file_send_status', 'description':
             'Read this account’s saved file-send job. succeeded includes a WhatsApp '
             'message ID; unknown_outcome requires reconciliation, never blind retry.',
             'inputSchema': {'type': 'object', 'additionalProperties': False,
                 'required': ['job_id'], 'properties': {'job_id': string(128)}},
             'annotations': {'readOnlyHint': True, 'destructiveHint': False,
                             'idempotentHint': True, 'openWorldHint': False}}]

    def call(self, account, tool, args):
        try:
            with self._lock:
                if self._closing or account not in self.bindings or type(args) is not dict:raise ValueError()
                if tool == 'file_send_status':
                    if set(args) != {'job_id'}:raise ValueError()
                    return self.ledger.status(account, args['job_id'])
                if tool != 'send_file':raise ValueError()
                required = {'request_key','recipient','source_url','file_name'}
                if not required <= set(args) or set(args)-required-{'caption','mime_type'}:raise ValueError()
                key = identifier(args['request_key'])
                recipients, backend = self.bindings[account]
                if args['recipient'] not in recipients:raise ValueError()
                for field, maximum in (('source_url',4096),('file_name',255),('caption',4096),('mime_type',128)):
                    value=args.get(field,'' if field=='caption' else 'application/octet-stream')
                    if type(value) is not str or len(value)>maximum or (field!='caption' and not value):raise ValueError()
                url=urlsplit(args['source_url'])
                if url.scheme!='https' or not url.hostname or url.username or url.password or url.fragment:raise ValueError()
                if any(c in args['file_name'] for c in '/\\\r\n\0'):raise ValueError()
                payload=dict(recipient=args['recipient'],source_url=args['source_url'],file_name=args['file_name'],
                    caption=args.get('caption',''),mime_type=args.get('mime_type','application/octet-stream'),
                    kind='document',data='',path='')
                fingerprint=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                approval='file_'+hashlib.sha256(key.encode()).hexdigest()
                job=self.ledger.reserve(account,approval,key,fingerprint)
                if job['state']!='queued':return job
                if account in self._active:
                    return self.ledger.finish(account,job['job_id'],'failed_before_dispatch')
                if not self.ledger.claim(account,job['job_id'],fingerprint):return self.ledger.status(account,job['job_id'])
                def run():
                    try:
                        receipt=backend.send(payload)
                        self.ledger.finish(account,job['job_id'],'succeeded',receipt)
                    except Exception:
                        self.ledger.finish(account,job['job_id'],'unknown_outcome')
                    finally:
                        payload.clear()
                        with self._lock:
                            self._active.pop(account,None)
                            if self._closing and not self._active:self.ledger.close()
                thread=threading.Thread(target=run,daemon=True)
                self._active[account]=thread
                try:thread.start()
                except Exception:
                    self._active.pop(account,None);payload.clear()
                    self.ledger.finish(account,job['job_id'],'unknown_outcome')
                return self.ledger.status(account,job['job_id'])
        except Exception:
            raise ValueError('File request denied or unavailable; check the existing job before retrying') from None

    def close(self):
        with self._lock:
            self._closing=True
            # In-flight dispatch remains durably uncertain if the process exits.
            if not self._active and self.ledger is not None:self.ledger.close()


def load_files(options, directory='/data/file-send-jobs', transport_factory=FileTransport):
    bindings={}
    for suffix in ('a','b'):
        prefix='person_'+suffix+'_file_'
        enabled=options.get(prefix+'enabled',False)
        if type(enabled) is not bool:raise ValueError('Invalid file sending configuration')
        if not enabled:continue
        recipients=options.get(prefix+'recipients')
        if type(recipients) is str:recipients=[r for r in re.split(r'[\s,]+',recipients.strip()) if r]
        if (type(recipients) is not list or not recipients
                or any(type(r) is not str or not re.fullmatch(r'[0-9]+(?:-[0-9]+)?@(s\.whatsapp\.net|g\.us|lid)',r) for r in recipients)):
            raise ValueError('File recipients must be explicit canonical WhatsApp addresses')
        bindings['person-'+suffix]=(frozenset(recipients),transport_factory(
            options[prefix+'upstream_url'],options[prefix+'token'],options[prefix+'ca_pem']))
    return FileService(bindings,directory)
