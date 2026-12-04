"""Optional staging-lifetime accounting. No daemon/startup wiring.

Wrap a fresh account controller before exposing it. Provider-worker accounting
remains separate; an upload ticket covers receiving/verified payload lifetime.
"""
import threading
from media_ledger import TransferError


class MaintainedUploads:
    TERMINAL = frozenset(('expired', 'cancelled', 'interrupted', 'succeeded', 'unknown_outcome'))

    def __init__(self, controller, participant):
        if not all(callable(getattr(participant, name, None)) for name in ('admit', 'finish')):
            raise TransferError('Upload maintenance participant required')
        self.controller, self.participant = controller, participant
        self.lock, self.begin_lock = threading.RLock(), threading.Lock()
        self.active, self.tickets, self.uncertain = 0, {}, set()
        self.closed = False

    @property
    def account(self): return self.controller.account

    @property
    def grant(self): return self.controller.grant

    @property
    def ledger(self): return self.controller.ledger

    @property
    def fingerprint(self): return self.controller.fingerprint

    @property
    def payloads(self): return self.controller.payloads

    def pending(self):
        self.settle()
        return self.controller.pending()

    def _settle(self):
        # lock held; no call can enter while checking cleanup and recording finish.
        if self.active: return
        for job, state in list(self.tickets.items()):
            if state != 'admitted': continue
            unknown = job in self.uncertain
            try:
                status = self.ledger.bound_status(self.account, job, self.fingerprint)
                if status['state'] not in self.TERMINAL: continue
                unknown = unknown or status['state'] == 'unknown_outcome'
                self.controller.payloads.release(self.account, job)
            except Exception:
                unknown = True
            self.tickets[job] = 'finished'  # one attempt; no repeat after lost ack
            try: self.participant.finish(job, unknown=unknown)
            except Exception: pass  # controller retains active/unknown; requires review

    def _run(self, function, *args, **kwargs):
        with self.lock:
            if self.closed: raise TransferError('Upload staging is closed')
            self.active += 1
        try: return function(*args, **kwargs)
        except Exception:
            with self.lock:
                self.uncertain.update(job for job, state in self.tickets.items() if state == 'admitted')
            raise
        finally:
            with self.lock:
                self.active -= 1
                self._settle()

    def begin(self, request_key):
        # Serialize only begins. Other operations retain existing concurrency,
        # including status/cancel while a provider send is in progress.
        def start():
            with self.begin_lock:
                c, g = self.controller, self.grant
                c._active()
                status = self.ledger.begin(self.account, request_key, self.fingerprint,
                    g.size, g.sha256, g.expires, single_use=True, max_seconds=g.MAX_SECONDS)
                job = status['job']
                if status['state'] == 'receiving':
                    with self.lock:
                        previous = self.tickets.get(job)
                        if previous is None:
                            self.tickets[job] = 'uncertain'
                            try: self.participant.admit(job, 'upload')
                            except Exception:
                                # The controller may have admitted. Do not allocate
                                # bytes, dispatch, retry admission or clear its ticket.
                                self.ledger.cancel(self.account, job)
                                raise TransferError('Upload maintenance confirmation unavailable') from None
                            self.tickets[job] = 'admitted'
                        elif previous != 'admitted':
                            raise TransferError('Upload maintenance review required')
                elif status['state'] not in self.TERMINAL:
                    with self.lock:
                        if self.tickets.get(job) != 'admitted':
                            raise TransferError('Upload maintenance admission missing')
                return c.begin(request_key)
        return self._run(start)

    def _tracked(self, function, job, *args, **kwargs):
        def run():
            with self.lock:
                if self.tickets.get(job) != 'admitted':
                    if function in (self.controller.commit, self.controller.execute):
                        status = self.ledger.bound_status(self.account, job, self.fingerprint)
                        if status['state'] in self.TERMINAL: return self.controller.status(job)
                    raise TransferError('Upload maintenance admission missing')
            return function(job, *args, **kwargs)
        return self._run(run)

    def upload(self, job, *args, **kwargs): return self._tracked(self.controller.upload, job, *args, **kwargs)
    def commit(self, job, *args, **kwargs): return self._tracked(self.controller.commit, job, *args, **kwargs)
    def status(self, *args, **kwargs): return self._run(self.controller.status, *args, **kwargs)
    def cancel(self, *args, **kwargs): return self._run(self.controller.cancel, *args, **kwargs)
    def execute(self, job, *args, **kwargs): return self._tracked(self.controller.execute, job, *args, **kwargs)

    def settle(self):
        """Trusted expiry sweep; does not cancel active jobs or grant admission."""
        with self.lock: self._settle()

    def close_staging(self):
        """After listener/worker drain: cancel staging and account for cleanup."""
        with self.lock:
            self.closed = True
            if self.active: return False
            for job, state in list(self.tickets.items()):
                if state == 'admitted': self.ledger.cancel(self.account, job)
            self._settle()
            return 'admitted' not in self.tickets.values()
