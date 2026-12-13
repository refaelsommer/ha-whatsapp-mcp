"""Generate a new isolated SELF route after WhatsApp has authenticated a device."""
from datetime import datetime, timezone
import hmac
import json
import re

from worker_archive_policy import aware_timestamp
from worker_policy import parse_profiles

# Pinned single-app native catalog with write preflight and signed reactions.
# The enrolled worker has no media coordinator or optional archive readers.
# Recompute with TestOwnerPhoneCatalog whenever the native catalog changes.
SELF_CATALOG_SHA256 = 'ef5494b215909df90ef8aa08c09828a136322fe44719f3e9996891189cb8363c'
SELF_TOOLS = {'message_context': 'chat_jid', 'typing': 'chat_jid', 'send_message': 'recipient'}
PUBLIC = frozenset(('invocation_start', 'invocation_finish', 'invocation_finish_status'))


# Never send a signed ingress session, URL credentials, query or fragment.
DASHBOARD_URL = re.compile(
    r'https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?/'
    r'(?:app/(?:[a-zA-Z0-9_-]+_)?whatsapp_mcp|hassio/ingress/[a-zA-Z0-9_-]+|[a-zA-Z0-9_-]+/ingress)/?'
)


def dashboard_url(value):
    if not isinstance(value,str) or not DASHBOARD_URL.fullmatch(value):
        raise ValueError('Expected a public HA dashboard address')
    return value


def route(ref, *, pairing=False):
    tools = [*SELF_TOOLS, 'invocation_start', 'invocation_finish']
    if pairing:
        tools.append('send_media')
    return dict(ref=ref, tools=tools)


def grant_windows(source, *, active):
    """Copy only the reviewed lifetimes. Do not mint unbounded grants."""
    base = json.loads(source['policy'])
    now = datetime.now(timezone.utc)
    windows = {}
    for op in SELF_TOOLS:
        grants = [g for g in base['grants'] if g['tool'] == op and g.get('argument_scope') == 'constrained']
        if len(grants) != 1:
            raise ValueError('Missing reviewed worker grant template')
        grant = grants[0]
        start = aware_timestamp(grant.get('starts_at'))
        end = aware_timestamp(grant.get('expires_at'))
        if start >= end or (active and not start <= now < end):
            raise ValueError('Owner phone grant window unavailable')
        windows[op] = dict(starts_at=grant['starts_at'], expires_at=grant['expires_at'])
    return windows


def build(source, ref, jid, names, generation, *, pairing=False):
    if not re.fullmatch(r'[1-9][0-9]{6,14}@s\.whatsapp\.net', jid or ''):
        raise ValueError('No verified phone identity')
    # Reuse only the backend revision, grant validity windows and the trusted
    # notification channel. No old credentials, recipient lists or chat access.
    base = json.loads(source['policy'])
    if (base.get('version') != 1 or not re.fullmatch('[a-f0-9]{40}', base.get('backend_revision',''))
            or not re.fullmatch('[a-f0-9]{64}', base.get('catalog_sha256',''))):
        raise ValueError('Unverified worker build metadata')
    # Distinct, restart-stable keys keep queued receipts recoverable without storing
    # another bearer in the dashboard database. Rotation follows the source key.
    def derive(purpose):
        data = json.dumps(['owner-phone-v1',ref,generation,purpose]).encode()
        return hmac.digest(source['token'].encode(), data, 'sha256').hex()
    manifest = dict(version=1, backend_revision=base['backend_revision'], catalog_sha256=SELF_CATALOG_SHA256)
    manifest['approval_id'] = 'owner-phone-' + generation
    manifest.update(account=ref, grants=[])
    windows = grant_windows(source, active=False)
    for op, field in SELF_TOOLS.items():
        manifest['grants'].append(dict(windows[op], tool=op, argument_scope='constrained', arguments={field:[jid]}))
    if pairing:
        # Only the pairing service can call this worker operation. Inherit the
        # approved validity window but never the template's actual recipients.
        media, = [g for g in base['grants'] if g['tool']=='send_media' and g.get('argument_scope')=='constrained']
        args = dict(recipient=[jid], kind=['image'], mime_type=['image/png'], path=[''], source_url=[''])
        if any(field!='recipient' and (field not in args or args[field][0] not in values)
               for field,values in media.get('arguments',{}).items()):
            raise ValueError('Incompatible pairing image grant')
        manifest['grants'].append(dict(tool='send_media', argument_scope='constrained',
            arguments=args, starts_at=media['starts_at'], expires_at=media['expires_at']))
    signal = {k:v for k,v in source['signal'].items() if k in ('bot_token','channel','webhook')}
    signal.update(label=ref.upper(), invocation_names=','.join(names), watches={})
    profile = dict(token=derive('worker'), policy=json.dumps(manifest), signal=signal,
                   send_recipients=[jid], invocation_source_events=True, cloud_write_preflight=True,
                   invocation_reactions=True, notice_edit_key=derive('notice'),
                   invocation_routes={jid:dict(automation='owner-phone-'+ref, editable=False, quote_required=True)})
    return parse_profiles(json.dumps({ref:profile}))[ref]


def request_language(text, names, fallback):
    # Exclude the invocation name when selecting the owner message language.
    text = text.strip()
    for name in sorted((name.strip() for name in names if name.strip()),key=len,reverse=True):
        if text[:len(name)].casefold()==name.casefold() and not text[len(name):len(name)+1].isalnum():
            text = text[len(name):]
            break
    words = re.findall(r'[א-ת]+|[a-zA-Z]+',text)
    he = sum('א'<=word[0]<='ת' for word in words)
    en = sum(word.lower() not in ('whatsapp','mcp','qr') and word.isascii() for word in words)
    return fallback if he==en else ('he' if he>en else 'en')
