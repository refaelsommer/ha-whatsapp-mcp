"""Offline asynchronous media dispatch; one worker per immutable account binding.

Caller stops admission first. If stop returns False, do not close a ledger still
used by a dispatch. Forced process termination is reconciled by the durable ledger.
The provider must impose a bounded network deadline; threads cannot undo a send.
"""
import threading
import time


class MediaWorkers:
    def __init__(self, controllers, interval=0.25):
        if type(interval) not in (float, int) or not 0 < interval <= 5:
            raise ValueError('Invalid worker interval')
        self.controllers = tuple(controllers)
        accounts = [c.grant.account for c in self.controllers]
        if len(set(accounts)) != len(accounts):
            raise ValueError('Duplicate worker account')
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
            self.threads.append(thread); thread.start()

    def _run(self, controller):
        try:
            while not self.stopping.is_set():
                controller.payloads.sweep()
                for job in controller.ledger.pending(controller.grant.account, controller.fingerprint):
                    if self.stopping.is_set(): return
                    controller.execute(job, should_stop=self.stopping.is_set)
                self.stopping.wait(self.interval)
        except Exception:
            # Storage/policy faults halt dispatch; never log private provider data.
            self.failed.set(); self.stopping.set()

    def stop(self, timeout=30):
        if type(timeout) not in (float, int) or timeout < 0: raise ValueError('Invalid stop timeout')
        self.stopping.set()
        deadline = time.monotonic() + timeout
        for thread in self.threads: thread.join(max(0, deadline - time.monotonic()))
        return not any(thread.is_alive() for thread in self.threads)
