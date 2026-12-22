"""Bounded original document sender. Inject an authorized account's write_approved_chat."""
import base64
import hashlib
import time

LIMIT = 2_000_000_000
CHUNK = 256 * 1024
MAX_PAGE = 5 * 1024 * 1024


def stage_video(call, alias, source, filename, request_key, caption='', *, checkpoint, client_limit=MAX_PAGE, status_seconds=120):
    return stage_document(call, alias, source, filename, request_key, caption, mime_type='video/mp4',
                          checkpoint=checkpoint, client_limit=client_limit, status_seconds=status_seconds)


def stage_document(call, alias, source, filename, request_key, caption='', *, checkpoint,
                   mime_type='application/octet-stream', client_limit=MAX_PAGE, status_seconds=120):
    """One explicit intent. Persist the private job handle before upload. Never auto-retry."""
    def step(stage, **fields):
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
        offset += len(data)
        if page['received'] != offset or page['size'] != size:
            raise RuntimeError('Unconfirmed chunk offset')
    if source.read(1):
        raise ValueError('Source changed')
    result = step('commit', **handle)
    deadline = time.monotonic() + status_seconds
    while True:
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


def download_document(call, alias, message_id, *, client_limit=MAX_PAGE):
    """Return a private seekable temporary file only after full verification. Caller closes it."""
    import tempfile
    if type(client_limit) is not int or not 1 <= client_limit <= MAX_PAGE:
        raise ValueError('Choose a download page size through 5 MiB')
    output = tempfile.TemporaryFile()
    try:
        digest = hashlib.sha256()
        offset = 0
        identity = None
        deadline = time.monotonic() + 20 * 60
        while True:
            reply = call(alias=alias, message_id=message_id, file_output='original',
                         byte_offset=offset, byte_limit=client_limit)
            page = reply['structuredContent']
            if reply.get('isError'):
                raise RuntimeError('Document download denied or unavailable')
            if page.get('error_code') == 'AUDIO_PREPARING' and page.get('state') == 'processing':
                delay = page['retry_after_seconds']
                if offset or type(delay) is not int or not 1 <= delay <= 30 or time.monotonic() + delay >= deadline:
                    raise RuntimeError('Invalid or expired preparation')
                time.sleep(delay)
                continue
            if 'error_code' in page:
                raise RuntimeError('Document download stopped')
            size = page['bytes']
            current = (size, page['mime_type'], page['sha256'])
            if (type(size) is not int or not 1 <= size <= LIMIT or page['source_kind'] != 'file'
                    or identity is not None and identity != current
                    or type(page['byte_offset']) is not int or page['byte_offset'] != offset
                    or len(page['base64']) > 4*((client_limit+2)//3)):
                raise ValueError('Invalid or changed file metadata')
            identity = current
            data = base64.b64decode(page['base64'], validate=True)
            end = offset + len(data)
            if (not 0 < len(data) <= client_limit or end > size or type(page['byte_count']) is not int
                    or len(data) != page['byte_count'] or hashlib.sha256(data).hexdigest() != page['chunk_sha256']
                    or page['complete'] is not (end == size)
                    or (end == size and 'next_byte_offset' in page)
                    or (end < size and (type(page.get('next_byte_offset')) is not int or page['next_byte_offset'] != end))):
                raise ValueError('Invalid document page')
            if output.write(data) != len(data):
                raise OSError('Incomplete file write')
            digest.update(data)
            offset = end
            if end == size:
                if digest.hexdigest() != page['sha256']:
                    raise ValueError('Document digest mismatch')
                output.seek(0)
                return output
    except BaseException:
        output.close()
        raise
