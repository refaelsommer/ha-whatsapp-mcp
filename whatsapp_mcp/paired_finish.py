"""Optional paired SELF reply. Enrollment alone never authorizes a picture."""
from contextvars import ContextVar
from hashlib import sha256
import json
import time

from accounts import account_is_current
from chat_alias import alias_for_chat
from chat_payloads import validate_native_fields
from chat_permissions import standing_grant
from legacy_permissions import blocked, current

# Leave room for the checkpoint, caption and other fields in the 1 MiB envelope.
current_binding = ContextVar('paired_finish_binding',default=None)
PNG_BASE64_LIMIT = 896 * 1024


def extend(entry):
    entry['description'] += (
        ' Synchronous only: failed=true with text requests ❌ instead of ✅ for a failure explanation. '
        'cancel=true alone closes failed preparation with ❌ and no reply. Never finish after a user stop. '
        'Only when start returns self_png_reply=true and the owner requested a generated image, '
        'supply image_png_base64 with text as the AI caption. One SELF PNG, entire request <=1 MiB. '
        'Never replay or follow a completed request with a separate send.')
    entry['inputSchema']['properties'].update(
        failed=dict(type='boolean'), image_png_base64=dict(type='string',minLength=1,maxLength=PNG_BASE64_LIMIT))
    return entry


def fingerprint(text, failed, image):
    if not failed and image is None:
        return sha256(text.encode()).hexdigest()
    return sha256(json.dumps([text,failed,image],separators=(',',':')).encode()).hexdigest()


def permitted(db, pairing, ref, generation, chat, profile, endpoint):
    from owner_requests import settings
    if (not getattr(pairing,'include_enrolled',False) or pairing.managed.get(ref) != chat
            or 'send_media' not in endpoint.allowed_tools or not account_is_current(db,ref,generation)
            or not db.execute('SELECT 1 FROM owner_auto_phones WHERE target=? AND generation=? AND jid=?',
                              (ref,generation,chat)).fetchone()):
        return False
    alias = alias_for_chat(profile['token'],ref,generation,chat)
    if (not settings(db,ref,generation)['self_image']
            or not standing_grant(db,(ref,generation,alias),write=True)
            or blocked(db,ref,generation,'send_media','recipient',chat)):
        return False
    expected = dict(recipient=[chat],kind=['image'],mime_type=['image/png'],path=[''],source_url=[''])
    return any(g.get('tool')=='send_media' and g.get('argument_scope')=='constrained'
               and g.get('arguments')==expected and current(g,time.time())
               for g in json.loads(profile['policy'])['grants'])


def validate_image(data):
    validate_native_fields('send_media',dict(kind='image',mime_type='image/png',data=data))
