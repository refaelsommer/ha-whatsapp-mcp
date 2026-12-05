"""Rebind a reviewed, unchanged account catalog to its replacement worker build."""
import hashlib
import json
import re

from accounts import SLOTS


def rebind_policy(raw, reference, backup_sha256, previous_revision, replacement_revision,
                  replacement_catalog):
    """Return private manifest bytes for staging; never install or activate grants."""
    if (reference not in SLOTS or len(raw) > 65536
            or hashlib.sha256(raw).hexdigest() != backup_sha256
            or not all(re.fullmatch('[a-f0-9]{40}', rev)
                       for rev in (previous_revision, replacement_revision))
            or not re.fullmatch('[a-f0-9]{64}', replacement_catalog)):
        raise ValueError('Invalid migration evidence')

    def unique(pairs):
        mapping = dict(pairs)
        if len(mapping) != len(pairs):
            raise ValueError('Duplicate policy key')
        return mapping

    policy = json.loads(raw.decode('utf-8'), object_pairs_hook=unique)
    if (not isinstance(policy, dict) or policy.get('account') != reference
            or policy.get('backend_revision') != previous_revision
            or policy.get('catalog_sha256') != replacement_catalog):
        raise ValueError('Policy does not match the reviewed account and catalog')
    # Preserve every grant byte, including numbers and timestamps. Refuse
    # ambiguous encodings or a revision key repeated inside a nested object.
    pattern = rb'("backend_revision"\s*:\s*")' + previous_revision.encode() + rb'"'
    updated, count = re.subn(pattern, lambda m: m[1] + replacement_revision.encode() + b'"', raw)
    policy['backend_revision'] = replacement_revision
    if count != 1 or json.loads(updated, object_pairs_hook=unique) != policy:
        raise ValueError('Cannot safely rebind policy revision')
    return updated
