"""Explicit read-only parent identity acquisition for trusted operator startup.

Clients are configured by trusted installation code. No endpoint discovery,
standby requests, listener startup, journal writes or permission creation.
"""
from cloud_account_observation import ROLES
from cloud_standby_transport import StandbyClient
from cloud_standby_request import StandbyRequestError


def bind_standby_parents(clients):
    """Acquire all three identities or return no bindings; never retry a failure.

    Each client's existing transport bounds its exchange and pins the returned
    boot identity. A subsequent request cannot silently follow a restarted parent.
    Partial reads may have occurred on failure, but no standby write is performed.
    """
    try:
        if type(clients) is not dict or set(clients)!=set(ROLES):raise ValueError()
        frozen=dict(clients)
        if any(type(client) is not StandbyClient or client.account!=role
               for role,client in frozen.items()):raise ValueError()
        result={}
        for role in ROLES:
            client=frozen[role];identity=client.identity()
            result[role]=dict(profile_digest=identity['profile_digest'],
                              runtime_id=identity['runtime_id'],request=client.request)
        return result
    except Exception:
        raise StandbyRequestError('Parent identities unavailable; startup not bound') from None
