"""Bounded in-memory synthetic transfers. No filesystem, network or WhatsApp I/O."""
import base64
import binascii
import hashlib
import re
import secrets
import threading
import time

MAX_BYTES = 65536
CHUNK_BYTES = 4096
TTL = 300
MAX_JOBS = 4


def schema(properties, required):
    return {'type': 'object', 'properties': properties, 'required': required, 'additionalProperties': False}


JOB = {'type': 'string', 'pattern': '^test_[a-f0-9]{32}$'}
TOOLS = [
    ('synthetic_begin', False, schema({'request_key': {'type': 'string', 'pattern': '^[a-zA-Z0-9_-]{1,64}$'}, 'size': {'type': 'integer', 'minimum': 1, 'maximum': MAX_BYTES}, 'sha256': {'type': 'string', 'pattern': '^[a-f0-9]{64}$'}}, ['request_key', 'size', 'sha256']), 'Create a synthetic upload job. Same request_key and metadata reuse the job until expiry.'),
    ('synthetic_upload_chunk', False, schema({'job_id': JOB, 'offset': {'type': 'integer', 'minimum': 0}, 'data_base64': {'type': 'string', 'maxLength': 5464}}, ['job_id', 'offset', 'data_base64']), 'Upload up to 4096 decoded bytes in order. Identical chunk retries are safe.'),
    ('synthetic_commit', False, schema({'job_id': JOB}, ['job_id']), 'Queue asynchronous SHA-256 verification. Poll synthetic_status; does not send any message.'),
    ('synthetic_status', True, schema({'job_id': JOB}, ['job_id']), 'Read upload, queued, ready or failed state. Unknown and expired jobs are not found.'),
    ('synthetic_download_chunk', True, schema({'job_id': JOB, 'offset': {'type': 'integer', 'minimum': 0}}, ['job_id', 'offset']), 'Download at most 4096 bytes from a verified synthetic upload. Returns chunk SHA-256.'),
    ('synthetic_release', False, schema({'job_id': JOB}, ['job_id']), 'Erase synthetic payload immediately. Repeat calls succeed. Metadata stays until expiry for deduplication.'),
]


def catalog():
    return [{'name': name, 'description': description + ' Synthetic test only; no WhatsApp access.', 'inputSchema': spec,
             'annotations': {'readOnlyHint': read, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': False}}
            for name, read, spec, description in TOOLS]


class Transfers:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.jobs = {}
        self.lock = threading.Lock()

    def sweep(self):
        with self.lock:
            now = self.clock()
            for key in list(self.jobs):
                if self.jobs[key]['deadline'] <= now:
                    self.erase(self.jobs.pop(key))

    @staticmethod
    def erase(job):
        job['data'][:] = b'\0' * len(job['data'])
        job['data'].clear()

    def view(self, account, identifier, job):
        return {'account': account, 'job_id': identifier, 'state': job['state'], 'size': job['size'],
                'received': job['received'], 'sha256': job.get('actual_sha256'),
                'expires_in_seconds': max(0, int(job['deadline'] - self.clock())), 'whatsapp_access': False}

    def verify(self, key):
        with self.lock:
            job = self.jobs.get(key)
            if job is None or job['state'] != 'queued': return
            if job['deadline'] <= self.clock():
                self.erase(self.jobs.pop(key)); return
            job['actual_sha256'] = hashlib.sha256(job['data']).hexdigest()
            job['state'] = 'ready' if job['actual_sha256'] == job['expected_sha256'] else 'failed'
            if job['state'] == 'failed': self.erase(job)

    def call(self, account, name, args):
        spec = next((spec for tool, _, spec, _ in TOOLS if tool == name), None)
        if spec is None: raise ValueError('Unknown synthetic tool')
        if not isinstance(args, dict) or set(args) != set(spec['required']): raise ValueError('Invalid arguments')
        for key, value in args.items():
            field = spec['properties'][key]
            if field['type'] == 'integer':
                if type(value) is not int or value < field.get('minimum', 0) or value > field.get('maximum', MAX_BYTES): raise ValueError('Invalid integer')
            elif not isinstance(value, str) or len(value) > field.get('maxLength', 128) or ('pattern' in field and re.fullmatch(field['pattern'], value) is None): raise ValueError('Invalid string')
        self.sweep()
        with self.lock:
            if name == 'synthetic_begin':
                for (owner, identifier), job in self.jobs.items():
                    if owner == account and job['request_key'] == args['request_key']:
                        if (job['size'], job['expected_sha256']) != (args['size'], args['sha256']): raise ValueError('Request key conflict')
                        return self.view(account, identifier, job)
                if sum(owner == account for owner, _ in self.jobs) >= MAX_JOBS: raise ValueError('Synthetic job quota reached; release payloads and wait for expiration')
                identifier = 'test_' + secrets.token_hex(16)
                job = dict(request_key=args['request_key'], size=args['size'], expected_sha256=args['sha256'], data=bytearray(), received=0, state='uploading', deadline=self.clock() + TTL)
                self.jobs[(account, identifier)] = job
                return self.view(account, identifier, job)
            identifier = args['job_id']; key = (account, identifier)
            job = self.jobs.get(key)
            if name == 'synthetic_release':
                if job:
                    self.erase(job); job['state'] = 'released'
                return {'account': account, 'job_id': identifier, 'state': 'released', 'whatsapp_access': False}
            if job is None: raise ValueError('Synthetic job not found or expired')
            if name == 'synthetic_upload_chunk':
                if job['state'] != 'uploading': raise ValueError('Job is not uploading')
                try: chunk = base64.b64decode(args['data_base64'], validate=True)
                except (ValueError, binascii.Error): raise ValueError('Invalid base64') from None
                offset = args['offset']
                if not 1 <= len(chunk) <= CHUNK_BYTES or offset + len(chunk) > job['size']: raise ValueError('Chunk size exceeds limits')
                if offset == len(job['data']): job['data'].extend(chunk); job['received'] = len(job['data'])
                elif offset + len(chunk) <= len(job['data']) and job['data'][offset:offset+len(chunk)] == chunk: pass
                else: raise ValueError('Chunk offset or retry content conflict')
            elif name == 'synthetic_commit':
                if job['state'] == 'uploading':
                    if len(job['data']) != job['size']: raise ValueError('Upload incomplete')
                    job['state'] = 'queued'
                    threading.Thread(target=self.verify, args=(key,), daemon=True).start()
                elif job['state'] not in ('queued', 'ready', 'failed'): raise ValueError('Job cannot be committed')
            elif name == 'synthetic_download_chunk':
                if job['state'] != 'ready': raise ValueError('Job is not ready')
                offset = args['offset']
                if offset >= job['size']: raise ValueError('Offset out of range')
                chunk = bytes(job['data'][offset:offset+CHUNK_BYTES])
                return dict(self.view(account, identifier, job), offset=offset, next_offset=offset+len(chunk), eof=offset+len(chunk)==job['size'], data_base64=base64.b64encode(chunk).decode(), chunk_sha256=hashlib.sha256(chunk).hexdigest())
            return self.view(account, identifier, job)


transfers = Transfers()


def start_reaper():
    def run():
        while True:
            time.sleep(1)
            transfers.sweep()
    threading.Thread(target=run, daemon=True).start()
