"""Optional same-chat owner image replies under existing Write authority."""
from contextvars import ContextVar
from hashlib import sha256
import json

from accounts import account_is_current
from chat_alias import alias_for_chat
from chat_payloads import validate_native_fields
from chat_permissions import standing_grant
from legacy_permissions import blocked

# Leave room for the checkpoint, caption and other fields in the 1 MiB envelope.
current_binding = ContextVar('image_finish_binding',default=None)
PNG_BASE64_LIMIT = 896 * 1024


def extend(entry):
    entry['description'] += (
        ' Synchronous only: failed=true with text requests ❌ instead of ✅ for a failure explanation. '
        'cancel=true alone closes failed preparation with ❌ and no reply. Never finish after a user stop. '
        'Only when start returns image_reply_allowed=true and the owner requested a generated image, '
        'supply image_png_base64 with text as the AI caption. One PNG in this same Write chat, entire request <=1 MiB. '
        'Never replay or follow a completed request with a separate send.')
    entry['inputSchema']['properties'].update(
        failed=dict(type='boolean'), image_png_base64=dict(type='string',minLength=1,maxLength=PNG_BASE64_LIMIT))
    return entry


def fingerprint(text, failed, image):
    if not failed and image is None:
        return sha256(text.encode()).hexdigest()
    return sha256(json.dumps([text,failed,image],separators=(',',':')).encode()).hexdigest()


def direct():
    from cloud_catalog import all_chats_binding, cross_account_call, requesting_only
    return not cross_account_call.get() and not requesting_only.get() and all_chats_binding.get() is None


def permitted(db, ref, generation, chat, profile, endpoint, workers):
    from owner_requests import settings
    if (not workers or not profile.get('token') or not direct()
            or 'send_media' not in endpoint.allowed_tools or not account_is_current(db,ref,generation)
            or not settings(db,ref,generation)['image_reply']):
        return False
    alias = alias_for_chat(profile['token'],ref,generation,chat)
    return bool(standing_grant(db,(ref,generation,alias),write=True)
                and not blocked(db,ref,generation,'send_media','recipient',chat))


def validate_image(data):
    validate_native_fields('send_media',dict(kind='image',mime_type='image/png',data=data))
