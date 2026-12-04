"""Explicit protected write grants; constructing a service performs no network I/O."""
import threading
from send_ledger import SendLedger
from upstream import WriteTransport
from write_policy import WriteBinding, WriteGrant, WriteGateway, WriteDenied
from write_worker import WriteWorkers


class WriteService:
    def __init__(self, ledger=None, gateway=None):
        self.ledger = ledger
        self.gateway = gateway
        self.workers = WriteWorkers(gateway) if gateway is not None else None
        self._lock = threading.RLock()
        self._stopping = False

    def start(self):
        if self.workers is not None:
            self.workers.start()

    def catalog(self, account):
        with self._lock:
            if self.gateway is None or self._stopping:
                return []
            tools = self.gateway.catalog(account)
            return tools if self.workers.healthy else [t for t in tools if t['name']=='approved_text_status']

    def call(self, account, tool, args):
        with self._lock:
            if self.gateway is None or self._stopping:
                raise WriteDenied('Write scope unavailable')
            if tool == 'approved_text_send' and not self.workers.healthy:
                raise WriteDenied('Send workers unavailable')
            return self.gateway.call(account, tool, args)

    def close(self, timeout=35):
        with self._lock:
            self._stopping = True
        drained = self.workers is None or self.workers.stop(timeout)
        if drained and self.ledger is not None:
            self.ledger.close()
        return drained


def load_writes(options, directory='/data/text-jobs', transport_factory=WriteTransport,
                ledger_factory=SendLedger, clock=None):
    if not isinstance(options, dict):
        raise WriteDenied('Invalid write configuration')
    bindings=[]
    # Validate every account before opening/recovering durable state.
    for account in ('a','b'):
        prefix='person_'+account+'_write_'
        enabled=options.get(prefix+'enabled',False)
        if type(enabled) is not bool:
            raise WriteDenied('Invalid write configuration')
        if not enabled:
            continue
        try:
            grant=WriteGrant('person-'+account,options[prefix+'approval_id'],
                options[prefix+'chat_ref'],options[prefix+'canonical_jid'],
                options[prefix+'text'],options[prefix+'reply_to'],
                options[prefix+'starts_at'],options[prefix+'expires_at'],True)
            backend=transport_factory(options[prefix+'upstream_url'],
                options[prefix+'token'],options[prefix+'ca_pem'])
            bindings.append(WriteBinding(grant,backend))
        except Exception:
            raise WriteDenied('Invalid enabled write configuration for Person '+account.upper()) from None
    if not bindings:
        return WriteService()
    ledger=None
    try:
        ledger=ledger_factory(directory)
        gateway=WriteGateway(ledger,bindings,clock=clock)
        return WriteService(ledger,gateway)
    except Exception:
        if ledger is not None:
            ledger.close()
        raise WriteDenied('Write ledger unavailable') from None
