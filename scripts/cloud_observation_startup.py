"""Validate an explicit trusted launcher binding against effective account state.

No configuration discovery, credential reads, image attestation or activation.
The launcher must independently verify the artifact before supplying this binding.
"""
from cloud_account_observation import AccountObservationError
from cloud_protected_inventory import observation_profile


def validate_startup_binding(binding,account,features):
    if binding is None:return None
    try:
        if (type(binding) is not dict or set(binding)!={'version','account','artifact_digest','features'}
                or type(binding['version']) is not int or binding['version']!=1
                or account not in ('person-a','person-b','gateway') or binding['account']!=account
                or type(binding['features']) is not dict or binding['features']!=features
                or (account!='gateway' and features.get('managed') is not True)):raise ValueError()
        # Validate both dictionaries, since bool/int equality alone is inadequate.
        for profile in (binding['features'],features):
            observation_profile(account,profile,binding['artifact_digest'],root_owner=0,traversable_directories=True)
        return binding['artifact_digest']
    except Exception:
        raise AccountObservationError('Observation startup binding does not match effective account state') from None
