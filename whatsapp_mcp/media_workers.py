"""Offline asynchronous media dispatch; one worker per immutable account binding.

Caller stops admission first. If stop returns False, do not close a ledger still
used by a dispatch. Forced process termination is reconciled by the durable ledger.
The provider must impose a bounded network deadline; threads cannot undo a send.
"""
import threading
import time


class MediaWorkers:
    def __init__(self, controllers, interval=0.25, *, maintenance=None):
        if type(interval) not in (float, int) or not 0 < interval <= 5:
            raise ValueError('Invalid worker interval')
        self.controllers = tuple(controllers)
        accounts = [c.account for c in self.controllers]
        if len(set(accounts)) != len(accounts):
            raise ValueError('Duplicate worker account')
        if maintenance is not None and (type(maintenance) is not dict or set(maintenance)!=set(accounts)
                or any(not callable(getattr(client,method,None)) for client in maintenance.values() for method in ('admit','finish'))):
            raise ValueError('Maintenance participants must match worker accounts')
        self.maintenance = dict(maintenance) if maintenance is not None else {}
        self.interval = interval
        self.stopping, self.failed = threading.Event(), threading.Event()
        self.threads = []
        self.started = False

    @property
    def healthy(self):
        return self.started and not self.stopping.is_set() and not self.failed.is_set()

    def start(self):
        if self.started or self.stopping.is_set(): raise RuntimeError('Workers cannot restart in place')
        self.started = True
        for controller in self.controllers:
            thread = threading.Thread(target=self._run, args=(controller,), daemon=True)
            thread.start()
            self.threads.append(thread)

    def _run(self, controller):
        try:
            while not self.stopping.is_set():
                controller.payloads.sweep()
                for job in controller.pending():
                    if self.stopping.is_set(): return
                    self._execute(controller, job)
                self.stopping.wait(self.interval)
        except Exception:
            # Storage/policy faults halt dispatch; never log private provider data.
            self.failed.set(); self.stopping.set()

    def _execute(self, controller, job):
        participant = self.maintenance.get(controller.account)
        if participant is None:
            return controller.execute(job, should_stop=self.stopping.is_set)
        # Stable job identity, committed admission before any provider preflight
        # or send. A missing confirmation halts the worker without dispatch.
        participant.admit(job, 'provider')
        try:
            result = controller.execute(job, should_stop=self.stopping.is_set)
        except Exception:
            try: participant.finish(job, unknown=True)
            except Exception: pass  # Keep the admitted ticket unresolved.
            raise
        known = type(result) is dict and result.get('state') in ('succeeded','cancelled','expired','interrupted')
        participant.finish(job, unknown=not known)
        if not known:
            # Includes an interrupted pre-claim/competing-worker return. Do not
            # silently recycle an admitted ticket or resume under a new ID.
            raise RuntimeError('Media dispatch requires maintenance review')
        return result

    def stop(self, timeout=30):
        if type(timeout) not in (float, int) or timeout < 0: raise ValueError('Invalid stop timeout')
        self.stopping.set()
        deadline = time.monotonic() + timeout
        for thread in self.threads: thread.join(max(0, deadline - time.monotonic()))
        return not any(thread.is_alive() for thread in self.threads)
