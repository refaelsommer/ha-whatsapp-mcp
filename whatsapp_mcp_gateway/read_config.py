"""Load explicit read approvals from protected HA options, without network calls."""
from read_policy import Binding, ReadGateway, ReadScope, ReadDenied
from upstream import ReadTransport


def load_reads(options, transport_factory=ReadTransport, clock=None):
    if not isinstance(options, dict):
        raise ReadDenied('Invalid read configuration')
    bindings=[]
    for account in ('a','b'):
        prefix='person_'+account+'_read_'
        enabled=options.get(prefix+'enabled',False)
        if type(enabled) is not bool:
            raise ReadDenied('Invalid read configuration')
        if not enabled:
            continue  # Disabled accounts do not parse credentials or construct adapters.
        try:
            scope=ReadScope('person-'+account, options[prefix+'chat_ref'],
                options[prefix+'canonical_jid'],options[prefix+'since'],
                options[prefix+'until'],options[prefix+'expires_at'],True)
            backend=transport_factory(options[prefix+'upstream_url'],
                options[prefix+'token'],options[prefix+'ca_pem'])
            bindings.append(Binding(scope,backend))
        except Exception:
            raise ReadDenied('Invalid enabled read configuration for Person '+account.upper()) from None
    return ReadGateway(bindings,clock=clock)
