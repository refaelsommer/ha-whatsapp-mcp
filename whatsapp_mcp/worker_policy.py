"""Provision the native worker's account-bound MCP policy from private HA options."""
import json
import os
from pathlib import Path
import re

from accounts import SLOTS
from worker_signals import validate_signal


def parse_profiles(raw):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError('Duplicate worker policy field')
        return result
    profiles = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(profiles, dict) or not profiles.keys() <= set(SLOTS):
        raise ValueError('Invalid worker account references')
    tokens = set()
    labels = set()
    for ref, profile in profiles.items():
        if (not isinstance(profile, dict) or not {'token', 'policy'} <= profile.keys()
                or profile.keys() - {'token', 'policy', 'reaction_chats', 'send_recipients', 'signal'}):
            raise ValueError('Invalid worker policy fields')
        token, policy = profile['token'], profile['policy']
        if (not isinstance(token, str) or not re.fullmatch('[A-Za-z0-9_-]{32,512}', token)
                or token in tokens or not isinstance(policy, str)
                or not 0 < len(policy.encode()) <= 65536):
            raise ValueError('Invalid worker policy or credential')
        manifest = json.loads(policy, object_pairs_hook=unique)
        if not isinstance(manifest, dict) or manifest.get('account') != ref:
            raise ValueError('Worker policy account mismatch')
        for field in ('reaction_chats', 'send_recipients'):
            chats = profile.get(field, [])
            if (not isinstance(chats, list) or len(chats) > 256
                    or not all(isinstance(chat, str) and re.fullmatch(
                        r'(?:[0-9]+(?:-[0-9]+)?@g\.us|[0-9]+@(?:s\.whatsapp\.net|lid))', chat)
                               for chat in chats)):
                raise ValueError('Exact account-local chat IDs required for ' + field)
        if 'signal' in profile:
            signal = profile['signal']
            validate_signal(signal)
            if signal['label'] in labels:
                raise ValueError('Signal labels must identify one account')
            labels.add(signal['label'])
        tokens.add(token)
    return profiles


def provision(profiles, root, ref, uid, env):
    env['WHATSAPP_MCP_READ_ONLY'] = 'true'
    env['WHATSAPP_MCP_ALLOW_RECIPIENTS'] = ''
    profile = profiles.get(ref)
    if profile is None:
        env['HA_DOT_CLOUD_ENABLED'] = 'false'
        return
    # Provided by the pinned native account image; it atomically writes the
    # protected files. The native worker validates the manifest at startup.
    from cloud_provision import configure_cloud
    root = Path(root)
    root.mkdir(mode=0o711, exist_ok=True)
    root.chmod(0o711)
    slot = root / ref
    slot.mkdir(mode=0o710, exist_ok=True)
    os.chown(slot, 0, uid)
    slot.chmod(0o710)
    options = {'cloud_endpoint_enabled': True, 'cloud_endpoint_token': profile['token'],
               'cloud_endpoint_policy': profile['policy']}
    if not configure_cloud(options, slot, ref, env['WHATSAPP_MCP_TOKEN'], uid, uid, env):
        raise OSError('Unable to provision account policy')
    chats = profile.get('reaction_chats', [])
    env['HA_DOT_REACTION_CHATS'] = ','.join(chats)
    env['HA_DOT_REACTION_READ'] = 'true' if chats else 'false'
    recipients = profile.get('send_recipients', [])
    if recipients:
        env['WHATSAPP_MCP_ALLOW_RECIPIENTS'] = ','.join(recipients)
        env['WHATSAPP_MCP_READ_ONLY'] = 'false'
