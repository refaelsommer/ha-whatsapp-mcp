"""Provision the native worker's account-bound MCP policy from private HA options."""
import json
import os
from pathlib import Path
import re

from accounts import SLOTS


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
    for ref, profile in profiles.items():
        if not isinstance(profile, dict) or set(profile) != {'token', 'policy'}:
            raise ValueError('Invalid worker policy fields')
        token, policy = profile['token'], profile['policy']
        if (not isinstance(token, str) or not re.fullmatch('[A-Za-z0-9_-]{32,512}', token)
                or token in tokens or not isinstance(policy, str)
                or not 0 < len(policy.encode()) <= 65536):
            raise ValueError('Invalid worker policy or credential')
        manifest = json.loads(policy, object_pairs_hook=unique)
        if not isinstance(manifest, dict) or manifest.get('account') != ref:
            raise ValueError('Worker policy account mismatch')
        tokens.add(token)
    return profiles


def provision(profiles, root, ref, uid, env):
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
