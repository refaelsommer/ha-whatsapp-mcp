"""Bounded original document sender. Inject an authorized account's write_approved_chat."""
import base64
from concurrent.futures import ThreadPoolExecutor
import re
import hashlib
import json
import time

LIMIT = 2_000_000_000
CHUNK = 256 * 1024
MAX_WINDOW = 3
BASE64_BLOCK = 64 * 1024  # Multiple of four, in encoded characters.
MAX_PAGE = 5 * 1024 * 1024
FINISH_RESERVE = 30


def _cancelled(page):
    return (page.get('state') == 'cancelled' and page.get('reason_code') in ('cancelled_by_user','cancelled_by_bot')
            and page.get('automatic_retry') is False)


class InvocationGuard:
    """For invocation-backed transfers only. renew() uses the original executor and responder key."""

    def __init__(self, renew, epoch, lease_expires, source_deadline, clock=time.time):
        self.renew = renew
        self.epoch = epoch
        self.expires = lease_expires
        self.deadline = source_deadline
        self.clock = clock

    def check(self, stage):
        now = self.clock()
        if now >= self.expires or now + FINISH_RESERVE >= self.deadline:
            raise RuntimeError('Invocation deadline reached. Stop without retry.')
        # A cached expiry is not proof of current ownership after a reaction
        # removal. Check the exact original lease before each bounded operation.
        reply = self.renew()
        info = reply.get('structuredContent')
        if reply.get('content'):
            text = json.loads(reply['content'][0]['text'])
            if info is not None and info != text:
                raise RuntimeError('Conflicting lease receipts. Stop without retry.')
            info = text
        expires = info.get('expires') if isinstance(info,dict) else None
        if (reply.get('isError') or type(expires) is not int or type(info.get('epoch')) is not int
                or info['epoch'] != self.epoch or expires <= self.clock() + FINISH_RESERVE
                or self.clock() + FINISH_RESERVE >= self.deadline):
            raise RuntimeError('Invocation renewal unconfirmed. Stop without retry.')
        self.expires = expires


def stage_video(call, alias, source, filename, request_key, caption='', *, checkpoint, client_limit=MAX_PAGE, status_seconds=120, invocation=None):
    return stage_document(call, alias, source, filename, request_key, caption, mime_type='video/mp4',
                          checkpoint=checkpoint, client_limit=client_limit, status_seconds=status_seconds, invocation=invocation)


def stage_document(call, alias, source, filename, request_key, caption='', *, checkpoint,
                   mime_type='application/octet-stream', client_limit=MAX_PAGE, status_seconds=120, invocation=None):
    """One explicit intent. Persist the private job handle before upload. Never auto-retry."""
    def step(stage, **fields):
        if invocation is not None:
            invocation.check(stage)
        reply = call(alias=alias, operation='send_media', arguments=dict(kind='document', stage=stage, **fields))
        if reply.get('isError') or 'error_code' in reply.get('structuredContent', {}):
            raise RuntimeError('Document stage stopped: ' + reply.get('structuredContent', {}).get('error_code','unconfirmed'))
        return reply['structuredContent']

    if type(client_limit) is not int or not 1 <= client_limit <= MAX_PAGE:
        raise ValueError('Choose an upload page size through 5 MiB')
    if type(status_seconds) is not int or not 0 <= status_seconds <= 3600:
        raise ValueError('Choose 0–3600 seconds within the authorized status window')
    source.seek(0)
    digest, size = hashlib.sha256(), 0
    for block in iter(lambda: source.read(CHUNK), b''):
        size += len(block)
        if size > LIMIT:
            raise ValueError('File exceeds 2 GB (2000000000 bytes)')
        digest.update(block)
    if not size:
        raise ValueError('Empty file')
    sha = digest.hexdigest()
    source.seek(0)
    initial = step('begin', filename=filename, request_key=request_key, size=size, sha256=sha,
                   mime_type=mime_type, caption=caption)
    if _cancelled(initial):
        return initial
    handle = dict(job=initial['job'], proof=initial['proof'])
    checkpoint(handle.copy())
    if (initial['state'] != 'receiving' or initial['size'] != size or initial['sha256'] != sha
            or type(initial.get('chunk_bytes')) is not int or not 1 <= initial['chunk_bytes'] <= 10 * 1024 * 1024):
        raise RuntimeError('Reconcile existing job before proceeding')
    chunk_bytes = min(initial['chunk_bytes'], client_limit)
    offset = 0
    while offset < size:
        data = source.read(min(chunk_bytes, size-offset))
        if not data:
            raise ValueError('Source changed')
        page = step('chunk', **handle, offset=offset, sha256=hashlib.sha256(data).hexdigest(),
                    data_base64=base64.b64encode(data).decode('ascii'))
        if _cancelled(page):
            return page
        offset += len(data)
        if page['received'] != offset or page['size'] != size:
            raise RuntimeError('Unconfirmed chunk offset')
    if source.read(1):
        raise ValueError('Source changed')
    result = step('commit', **handle)
    deadline = time.monotonic() + status_seconds
    while True:
        if _cancelled(result):
            return result
        if result['job'] != handle['job'] or result['size'] != size or result['sha256'] != sha:
            raise RuntimeError('Job mismatch')
        if result['state'] == 'succeeded' and result.get('receipt'):
            return result['receipt']
        if result['state'] not in ('verified', 'dispatching'):
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(2, remaining))
        if time.monotonic() >= deadline:
            break
        result = step('status', **handle)
    raise RuntimeError('Delivery unconfirmed. Inspect same job status only.')


def _write_page(output, encoded, count, expected, whole):
    """Bound decoding scratch space independently of the selected page size."""
    if (not isinstance(encoded, str) or len(encoded) != 4*((count+2)//3)
            or encoded.find('=', 0, -2) != -1):
        raise ValueError('Invalid document page')
    chunk = hashlib.sha256()
    written = 0
    for pos in range(0, len(encoded), BASE64_BLOCK):
        block = base64.b64decode(encoded[pos:pos+BASE64_BLOCK], validate=True)
        if output.write(block) != len(block):
            raise OSError('Incomplete file write')
        written += len(block)
        chunk.update(block)
        whole.update(block)
    if written != count or chunk.hexdigest() != expected:
        raise ValueError('Invalid document page')


def download_document(call, alias, message_id, *, client_limit=MAX_PAGE, invocation=None, parallel=False, transfer_key=None, legacy_document_offset_max=None):
    """Return a private seekable temporary file only after full verification. Caller closes it. User cancellation returns the terminal result dict."""
    import tempfile
    if type(client_limit) is not int or not 1 <= client_limit <= MAX_PAGE:
        raise ValueError('Choose a download page size through 5 MiB')
    if type(parallel) is not bool:
        raise ValueError('Choose a supported download mode')
    if transfer_key is not None and (not isinstance(transfer_key,str) or not re.fullmatch('[0-9a-f]{64}',transfer_key)):
        raise ValueError('Use a private random 32-byte hex key')
    # Opt in only for a verified .303+ direct document on a stale catalog.
    legacy = legacy_document_offset_max is not None
    if legacy and (type(legacy_document_offset_max) is not int or not 0 <= legacy_document_offset_max < LIMIT
                   or parallel or transfer_key is not None):
        raise ValueError('Legacy documents require sequential paging and a verified client offset limit')
    window_id = None

    def fetch(start):
        options = dict(parallel=True) if parallel else {}
        if transfer_key is not None:
            options['transfer_key'] = transfer_key
        if start and parallel:
            options['window_id'] = window_id
        if legacy:
            response = call(alias=alias, message_id=message_id, byte_offset=start, byte_limit=client_limit)
            if response.get('structuredContent') is None and not response.get('isError'):
                response = dict(response, structuredContent=json.loads(response['content'][0]['text']))
            return response
        return call(alias=alias, message_id=message_id, file_output='original',
                    byte_offset=start, byte_limit=client_limit, **options)

    output = tempfile.TemporaryFile()
    try:
        digest = hashlib.sha256()
        offset = 0
        identity = None
        deadline = time.monotonic() + 20 * 60
        # One guarded batch at a time. Never schedule across a verification boundary.
        with ThreadPoolExecutor(max_workers=MAX_WINDOW) as pool:
            pending = []
            while True:
                if not pending:
                    if invocation is not None:
                        invocation.check('read')
                    if parallel and offset:
                        stop = min(identity[0], offset + MAX_WINDOW * client_limit)
                        pending = [pool.submit(fetch, pos) for pos in range(offset, stop, client_limit)]
                reply = pending.pop(0).result() if pending else fetch(offset)
                if reply.get('isError'):
                    raise RuntimeError('Document download denied or unavailable')
                page = reply['structuredContent']
                if _cancelled(page):
                    output.close()
                    return page
                if page.get('error_code') == 'AUDIO_PREPARING' and page.get('state') == 'processing':
                    delay = page['retry_after_seconds']
                    if offset or type(delay) is not int or not 1 <= delay <= 30 or time.monotonic() + delay >= deadline:
                        raise RuntimeError('Invalid or expired preparation')
                    del page, reply
                    time.sleep(delay)
                    continue
                if 'error_code' in page:
                    raise RuntimeError('Document download stopped')
                size = page['bytes']
                if parallel:
                    token = page.get('window_id')
                    if (not isinstance(token, str) or not re.fullmatch('[a-f0-9]{32}', token)
                            or window_id is not None and token != window_id
                            or type(page.get('window_pages')) is not int or page['window_pages'] != MAX_WINDOW):
                        raise ValueError('Missing or changed download window')
                    window_id = token
                current = (size, page['mime_type'], page['sha256'])
                if (type(size) is not int or not 1 <= size <= LIMIT or page['source_kind'] != 'file'
                        or identity is not None and identity != current
                        or type(page['byte_offset']) is not int or page['byte_offset'] != offset
                        or type(page['byte_count']) is not int):
                    raise ValueError('Invalid or changed file metadata')
                if legacy and (size-1)//client_limit*client_limit > legacy_document_offset_max:
                    raise ValueError('Original requires offsets outside this client schema. Stop and refresh discovery.')
                identity = current
                count = page['byte_count']
                end = offset + count
                if (not 0 < count <= client_limit or end > size
                        or parallel and count != min(client_limit, size-offset)
                        or page['complete'] is not (end == size)
                        or (end == size and 'next_byte_offset' in page)
                        or (end < size and (type(page.get('next_byte_offset')) is not int or page['next_byte_offset'] != end))):
                    raise ValueError('Invalid document page')
                if legacy and end < size and end > legacy_document_offset_max:
                    raise ValueError('Client offset limit exceeded')
                _write_page(output, page['base64'], count, page['chunk_sha256'], digest)
                # Drop the entire envelope before scheduling or waiting for more.
                del page, reply
                offset = end
                if end == size:
                    if digest.hexdigest() != identity[2]:
                        raise ValueError('Document digest mismatch')
                    if invocation is not None:
                        invocation.check('release')
                    output.seek(0)
                    return output
    except BaseException:
        output.close()
        raise
