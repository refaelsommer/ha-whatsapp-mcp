"""Field and size contract for account-scoped WhatsApp messages."""
import base64
import hashlib
import json
import re

MAX_TEXT_LENGTH = 4096
MAX_MESSAGE_ID_LENGTH = 128
MAX_POLL_OPTIONS = 12
MAX_REACTION_LENGTH = 32
MAX_INLINE_BASE64_LENGTH = 1024 * 1024
IMAGE_SIGNATURES = {'image/jpeg': b'\xff\xd8\xff', 'image/png': b'\x89PNG\r\n\x1a\n'}


def result(value, error=False):
    return dict(isError=error, structuredContent=value, content=[dict(type='text', text=json.dumps(value))])


def image_result(response):
    """Project one native image for clients that expose only JSON text."""
    if response.get('isError'):
        return response
    blocks = response.get('content')
    images = [b for b in (blocks if isinstance(blocks, list) else [])
              if isinstance(b, dict) and b.get('type') == 'image']
    if len(images) != 1:
        return result(dict(error_code='IMAGE_CONTENT_UNAVAILABLE',
                           reason='Expected one image block. Stop and verify the original attachment ID.'), True)
    mime = images[0].get('mimeType')
    encoded = images[0].get('data')
    if not isinstance(mime, str) or mime not in IMAGE_SIGNATURES:
        return result(dict(error_code='IMAGE_FORMAT_UNSUPPORTED',
                           reason='Only inline JPEG and PNG images support Base64 output. Check the media type.'), True)
    try:
        raw = base64.b64decode(encoded, validate=True) if isinstance(encoded, str) else b''
    except ValueError:
        raw = b''
    if not raw.startswith(IMAGE_SIGNATURES[mime]) or base64.b64encode(raw).decode('ascii') != encoded:
        return result(dict(error_code='IMAGE_CONTENT_INVALID',
                           reason='Image data or MIME signature is invalid. Discard the image and stop.'), True)
    return result(dict(mime_type=mime, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                       base64=encoded))


# Fields accepted by the account worker for dashboard-authorized calls. Drive
# jobs and URL/path media have separate admission and lifetime rules.
NATIVE_FIELDS = {
    'send_message': {'text', 'reply_to'},
    'send_poll': {'question', 'options', 'multiple'},
    'typing': {'on'},
    'edit_message': {'message_id', 'text'},
    'delete_message': {'message_id'},
    'react': {'message_id', 'emoji'},
    'send_media': {'kind', 'data', 'mime_type', 'file_name', 'caption'},
    'group_info': set(),
    'message_context': {'message_id', 'before', 'after'},
    'list_messages': {'limit', 'before', 'before_id'},
}
NATIVE_READS = {'group_info', 'message_context', 'list_messages'}


def validate_native_fields(op, fields):
    if fields.keys() - NATIVE_FIELDS[op]:
        raise ValueError('Unexpected chat operation fields')
    if op == 'send_message' and (not isinstance(fields.get('text'), str)
            or not fields['text'].strip() or len(fields['text']) > MAX_TEXT_LENGTH
            or ('reply_to' in fields and (not isinstance(fields['reply_to'], str)
                                          or not 1 <= len(fields['reply_to']) <= MAX_MESSAGE_ID_LENGTH))):
        raise ValueError('Invalid shared text send')
    if op == 'send_poll':
        options = fields.get('options')
        if (not isinstance(fields.get('question'), str) or not fields['question'].strip()
                or not isinstance(options, list) or not 2 <= len(options) <= MAX_POLL_OPTIONS
                or any(not isinstance(item, str) or not item.strip() for item in options)
                or len(set(options)) != len(options) or type(fields.get('multiple', False)) is not bool):
            raise ValueError('Invalid poll')
    if op == 'typing' and type(fields.get('on')) is not bool:
        raise ValueError('Invalid typing state')
    if op == 'edit_message' and (not isinstance(fields.get('text'), str) or not fields['text'].strip()):
        raise ValueError('Invalid edit text')
    if op in ('edit_message', 'delete_message') and (not isinstance(fields.get('message_id'), str)
            or not 1 <= len(fields['message_id'].strip()) <= MAX_MESSAGE_ID_LENGTH):
        raise ValueError('An exact outgoing message ID is required')
    if op == 'react' and (not isinstance(fields.get('message_id'), str)
            or not 1 <= len(fields['message_id']) <= MAX_MESSAGE_ID_LENGTH or not isinstance(fields.get('emoji'), str)
            or len(fields['emoji']) > MAX_REACTION_LENGTH):
        raise ValueError('Invalid reaction')
    if op == 'send_media':
        data = fields.get('data')
        if (fields.get('kind') not in ('image', 'audio', 'video', 'document')
                or not isinstance(data, str) or not 0 < len(data) <= MAX_INLINE_BASE64_LENGTH
                or any(not isinstance(value, str) for value in fields.values())):
            raise ValueError('Invalid inline media')
        if 'file_name' in fields and (fields['file_name'] in ('', '.', '..')
                or re.search(r'[/\\\x00-\x1f]', fields['file_name'])):
            raise ValueError('Invalid inline filename')
        try:
            decoded = base64.b64decode(data, validate=True)
        except ValueError as exc:
            raise ValueError('Invalid media base64') from exc
        if fields['kind'] == 'image':
            detected_type = next((mime for mime, signature in IMAGE_SIGNATURES.items()
                                  if decoded.startswith(signature)), None)
            if detected_type is None or fields.get('mime_type', detected_type) != detected_type:
                raise ValueError('Expected JPEG or PNG')
