"""Keyed preservation fingerprint for a trusted, complete private snapshot.

No files, network, token discovery or CLI. The collector must authenticate and
verify completeness separately; a digest cannot prove that omitted data exists.
Raw settings and the operator-owned key remain in memory and are never returned.
"""
import hashlib
import hmac
import json
import math

from cloud_rollout_journal import identifier

DOMAIN = b'ha-whatsapp-mcp/configuration-preservation/v1\0'


class ConfigurationDigestError(ValueError):
    pass


def _pairs(values):
    result = {}
    for key,value in values:
        if key in result: raise ValueError()
        result[key]=value
    return result


def _integer(value):
    if len(value)>20: raise ValueError()
    parsed=int(value)
    if not -(2**63) <= parsed < 2**63: raise ValueError()
    return parsed


def configuration_digest(raw, key):
    """Return HMAC-SHA256 hex, not a plain guessable hash of secret options."""
    try:
        if (type(raw) is not bytes or not 0 < len(raw) <= 1024*1024
                or type(key) is not bytes or not 32 <= len(key) <= 64):
            raise ValueError()
        value=json.loads(raw.decode('utf-8'),object_pairs_hook=_pairs,parse_int=_integer,
                         parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        fields={'component','slug','repository','options','system_options','protected_state'}
        if type(value) is not dict or set(value)!=fields:
            raise ValueError()
        if any(not identifier(value[field]) for field in ('component','slug','repository')):
            raise ValueError()
        # Empty option data can be a permissions-redacted response. The collector
        # must resolve that ambiguity, never hash an empty response as success.
        if any(type(value[field]) is not dict or not value[field]
               for field in ('options','system_options','protected_state')):
            raise ValueError()
        pending=[(value,0)];count=0
        while pending:
            item,depth=pending.pop();count+=1
            if depth>32 or count>10000: raise ValueError()
            if type(item) is dict:
                for name,child in item.items():
                    name.encode('utf-8')
                    pending.append((child,depth+1))
            elif type(item) is list:
                pending.extend((child,depth+1) for child in item)
            elif type(item) is str:
                item.encode('utf-8')
            elif type(item) is float:
                if not math.isfinite(item): raise ValueError()
            elif item is not None and type(item) not in (int,bool):
                raise ValueError()
        canonical=json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')
        return hmac.new(key,DOMAIN+canonical,hashlib.sha256).hexdigest()
    except (ValueError,TypeError,UnicodeError,RecursionError):
        raise ConfigurationDigestError('Configuration preservation snapshot unavailable') from None
