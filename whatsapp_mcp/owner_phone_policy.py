"""Generate a new isolated SELF route after WhatsApp has authenticated a device."""
import json
import re
import hmac

from worker_policy import parse_profiles

SELF_TOOLS = {'message_context': 'chat_jid', 'typing': 'chat_jid', 'send_message': 'recipient'}
PUBLIC = frozenset(('invocation_start', 'invocation_finish', 'invocation_finish_status'))


def route(ref):
    return dict(ref=ref, tools=[*SELF_TOOLS, 'invocation_start', 'invocation_finish'])


def build(source, ref, jid, names, generation):
    if not re.fullmatch(r'[1-9][0-9]{6,14}@s\.whatsapp\.net', jid or ''):
        raise ValueError('No verified phone identity')
    # Reuse only worker build metadata, grant validity windows and the trusted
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
    manifest = {k: base[k] for k in ('backend_revision','catalog_sha256','version')}
    manifest['approval_id'] = 'owner-phone-' + generation
    manifest.update(account=ref, grants=[])
    for op, field in SELF_TOOLS.items():
        grants = [g for g in base['grants'] if g['tool'] == op and g.get('argument_scope') == 'constrained']
        if len(grants) != 1:
            raise ValueError('Missing reviewed worker grant template')
        window = {k: grants[0][k] for k in ('starts_at','expires_at') if k in grants[0]}
        manifest['grants'].append(dict(window, tool=op, argument_scope='constrained', arguments={field:[jid]}))
    signal = {k:v for k,v in source['signal'].items() if k in ('bot_token','channel','webhook')}
    signal.update(label=ref.upper(), invocation_names=','.join(names), watches={})
    profile = dict(token=derive('worker'), policy=json.dumps(manifest), signal=signal,
                   send_recipients=[jid], invocation_source_events=True, cloud_write_preflight=True,
                   invocation_reactions=True, notice_edit_key=derive('notice'),
                   invocation_routes={jid:dict(automation='owner-phone-'+ref, editable=False, quote_required=True)})
    return parse_profiles(json.dumps({ref:profile}))[ref]
