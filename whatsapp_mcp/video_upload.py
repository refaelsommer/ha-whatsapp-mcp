"""Bounded outer document upload pages. The private coordinator still owns job state."""
import base64
import hashlib
import json
import re
import secrets
import threading

from chat_payloads import result
from config_json import unique_fields
from drive_jobs import MAX_DOCUMENT_BYTES
from runtime_config import SLOTS

BLOCK_BYTES = 256 * 1024
PAGE_BYTES = 5 * 1024 * 1024
MAX_ENCODED = 4 * ((PAGE_BYTES + 2) // 3)
ENVELOPE_BYTES = 16 * 1024
MAX_REQUEST = MAX_ENCODED + ENVELOPE_BYTES
LARGE_SLOT = threading.BoundedSemaphore(1)
DIRECT = {ref.replace('-', '_') + '__write_approved_chat' for ref in SLOTS}
BASE64 = re.compile(rb'[A-Za-z0-9+/]+={0,2}')
DATA = re.compile(rb'"(data_base64|data)"\s*:\s*"')
PROBE_ALIAS = 'CHAT_' + '0' * 32
INLINE_UPLOAD_HINT = (
    'The 1 MiB limit covers the entire inline JSON-RPC request including Base64. '
    f'For an authorized original document through {MAX_DOCUMENT_BYTES} bytes, only before dispatch and '
    'with direct standing Write and staging enabled, use the same account and alias on write_approved_chat '
    'operation=send_media with kind=document, stage=begin, stable request_key, filename, mime_type, caption, '
    'size and sha256. Use the returned job, proof and chunk_bytes for stage=chunk. Verify all offsets, '
    'commit once and verify the status receipt. Never switch routes after denial or uncertainty.')
CHUNK_UPLOAD_HINT = (
    f'Use at most begin.chunk_bytes ({PAGE_BYTES} decoded bytes maximum, smaller for client limits). '
    'Keep the same job and proof. Check stage=status and the confirmed offset before continuing. '
    'Use canonical data_base64, the chunk sha256 and no padding of the file. '
    'Stop on cancellation, denial or uncertainty. Never restart or repeat a commit.')


class InlineEnvelopeTooLarge(ValueError):
    """A recognized inline document. Reject without ever decoding or dispatching it."""


def parse_large(body):
    """Parse only a small JSON envelope and a single unescaped base64 field."""
    match = DATA.search(body, 0, ENVELOPE_BYTES)
    if not match:
        raise ValueError('Missing upload')
    start = match.end()
    end = body.find(b'"', start)
    if (end <= start or end-start > MAX_ENCODED or len(body)-(end-start) > ENVELOPE_BYTES
            or not BASE64.fullmatch(body, start, end)):
        raise ValueError('Invalid upload')
    # A unique sentinel proves that the large string was in the expected field.
    # Limit metadata before JSON parsing so arrays cannot amplify a large body.
    token = secrets.token_hex(16)
    envelope = body[:start] + token.encode() + body[end:]
    req = json.loads(envelope.decode('utf8'), object_pairs_hook=unique_fields)
    params = req.get('params') if isinstance(req, dict) else None
    outer = params.get('arguments') if isinstance(params, dict) else None
    fields = outer.get('arguments') if isinstance(outer, dict) else None
    if (match[1] == b'data' and isinstance(fields, dict) and fields.get('data') == token
            and 'stage' not in fields and fields.get('kind') == 'document'
            and outer.get('operation') == 'send_media' and isinstance(params.get('name'), str)
            and params['name'] in DIRECT and req.get('jsonrpc') == '2.0'
            and req.get('method') == 'tools/call' and type(req.get('id')) in (int, str)):
        raise InlineEnvelopeTooLarge(req['id'])
    if (not isinstance(fields, dict) or req.get('method') != 'tools/call'
            or not isinstance(params.get('name'), str) or params['name'] not in DIRECT
            or outer.get('operation') != 'send_media' or fields.get('kind') != 'document'
            or fields.get('stage') not in ('chunk','probe') or fields.get('data_base64') != token):
        raise ValueError('Only direct document uploads allow large requests')
    fields['data_base64'] = body[start:end].decode('ascii')
    return req


def decode(args):
    encoded = args.get('data_base64')
    if not isinstance(encoded, str) or not 0 < len(encoded) <= MAX_ENCODED:
        raise ValueError('Invalid chunk length')
    data = base64.b64decode(encoded, validate=True)
    if (not 0 < len(data) <= PAGE_BYTES or base64.b64encode(data).decode('ascii') != encoded
            or hashlib.sha256(data).hexdigest() != args.get('sha256')):
        raise ValueError('Invalid chunk digest or encoding')
    return data


def probe(args):
    """Synthetic transport check only. No chat lookup, job allocation or provider."""
    fields = args.get('arguments')
    if (set(args) == {'alias','operation','arguments'} and args['operation'] == 'send_media'
            and isinstance(fields, dict) and set(fields) == {'kind','stage','data_base64','sha256'}
            and fields['kind'] == 'document' and fields['stage'] == 'probe'):
        try:
            data = decode(fields)
            if not data.strip(b'\0'):
                return result(dict(state='probe_only', bytes=len(data), sha256=fields['sha256']))
        except ValueError:
            pass
    return result(dict(error_code='INVALID_UPLOAD_PROBE', automatic_retry=False, limit_bytes=PAGE_BYTES,
                       reason='Invalid synthetic upload probe. No job created.',
                       next_step=f'Use only 1–{PAGE_BYTES} zero bytes in data_base64 with matching sha256.'), True)
