"""Bounded original document sender. Inject an authorized account's write_approved_chat."""
import base64
import hashlib
import time

LIMIT = 2_000_000_000
CHUNK = 256 * 1024
MAX_PAGE = 5 * 1024 * 1024


def stage_video(call, alias, source, filename, request_key, caption='', *, checkpoint, client_limit=MAX_PAGE):
    return stage_document(call, alias, source, filename, request_key, caption, mime_type='video/mp4',
                          checkpoint=checkpoint, client_limit=client_limit)


def stage_document(call, alias, source, filename, request_key, caption='', *, checkpoint,
                   mime_type='application/octet-stream', client_limit=MAX_PAGE):
    """One explicit intent. Persist the private job handle before upload. Never auto-retry."""
    def step(stage, **fields):
        reply = call(alias=alias, operation='send_media', arguments=dict(kind='document', stage=stage, **fields))
        if reply.get('isError') or 'error_code' in reply.get('structuredContent', {}):
            raise RuntimeError('Document stage stopped: ' + reply.get('structuredContent', {}).get('error_code','unconfirmed'))
        return reply['structuredContent']

    if type(client_limit) is not int or not 1 <= client_limit <= MAX_PAGE:
        raise ValueError('Choose an upload page size through 5 MiB')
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
    for _ in range(60):
        if result['job'] != handle['job'] or result['size'] != size or result['sha256'] != sha:
            raise RuntimeError('Job mismatch')
        if result['state'] == 'succeeded' and result.get('receipt'):
            return result['receipt']
        if result['state'] not in ('verified', 'dispatching'):
            break
        time.sleep(2)
        result = step('status', **handle)
    raise RuntimeError('Delivery unconfirmed. Inspect same job status only.')
