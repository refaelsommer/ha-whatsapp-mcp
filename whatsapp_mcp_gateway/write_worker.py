"""One bounded background worker per configured account; no live startup wiring."""
import threading
import time


class WriteWorkers:
    def __init__(self, gateway, interval=0.25):
        if type(interval) not in (int, float) or not 0 < interval <= 5:
            raise ValueError('Invalid worker interval')
        self.gateway = gateway
        self.interval = interval
        self._stop = threading.Event()
        self._failed = threading.Event()
        self._threads = []
        self._started = False

    @property
    def healthy(self):
        return self._started and not self._stop.is_set() and not self._failed.is_set()

    def start(self):
        if self._started or self._stop.is_set():
            raise RuntimeError('Workers cannot restart in place')
        self._started = True
        for account in self.gateway.accounts():
            thread = threading.Thread(target=self._run, args=(account,), daemon=True)
            self._threads.append(thread)
            thread.start()

    def _run(self, account):
        try:
            while not self._stop.is_set():
                for job_id in self.gateway.pending(account):
                    if self._stop.is_set():
                        return
                    self.gateway.execute(account, job_id, should_stop=self._stop.is_set)
                self._stop.wait(self.interval)
        except Exception:
            # A storage/policy fault halts all dispatch. Never retry a failed
            # worker loop or expose an exception containing provider details.
            self._failed.set()
            self._stop.set()

    def stop(self, timeout=35):
        """False means an in-flight call remains. Do not close its ledger yet.

        The caller must stop accepting new work first. Transport deadlines bound
        normal drain time; process death leaves dispatching records for recovery.
        """
        if type(timeout) not in (int, float) or timeout < 0:
            raise ValueError('Invalid stop timeout')
        self._stop.set()
        deadline = time.monotonic() + timeout
        for thread in self._threads:
            thread.join(max(0, deadline-time.monotonic()))
        return not any(thread.is_alive() for thread in self._threads)
