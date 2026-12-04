"""Unwired account-local multi-file coordinator; injected provider only.

Reuses exact immutable per-job controllers. Only in-memory controllers retain
filename/caption/recipient metadata; restart never reconstructs a send payload.
"""
import threading
import time

from media_controller import MediaController
from media_ledger import TransferError

TERMINAL = {'expired', 'cancelled', 'interrupted', 'succeeded', 'unknown_outcome'}


class MediaManager:
    def __init__(self, policy, ledger, payloads, provider, clock=time.time):
        self.policy, self.ledger, self.payloads, self.provider = policy, ledger, payloads, provider
        self.account, self.fingerprint, self.clock = policy.account, policy.fingerprint(), clock
        self.lock, self.controllers = threading.RLock(), {}

    def _active(self):
        if not self.policy.starts <= self.clock() < self.policy.expires:
            raise TransferError('Media policy inactive')

    def status(self, job):
        with self.lock:
            result = self.ledger.admitted_status(self.account, job, self.fingerprint)
            if result['state'] in TERMINAL:
                self.payloads.release(self.account, job)
                self.controllers.pop(job, None)
            return result

    def begin(self, declaration):
        with self.lock:
            self._active()
            self.pending()  # Reap expired payloads/controllers before admission.
            result, grant = self.ledger.begin_admitted(self.policy, declaration)
            if result['state'] in ('receiving', 'verified'):
                controller = MediaController(grant, self.ledger, self.payloads, self.provider, self.clock)
                result = controller.begin(declaration['request_key'])
                self.controllers[result['job']] = controller
            return self.status(result['job'])

    def _controller(self, job):
        self.status(job)  # Account/policy check precedes lookup or payload access.
        controller = self.controllers.get(job)
        if controller is None:
            raise TransferError('Media payload unavailable; inspect job status')
        return controller

    def upload(self, job, offset, data, sha256):
        with self.lock:
            self._active()
            try:
                return self._controller(job).upload(job, offset, data, sha256)
            finally:
                self.status(job)

    def commit(self, job):
        with self.lock:
            self._active()
            status = self.status(job)
            if status['state'] in TERMINAL:
                return status
            try:
                return self._controller(job).commit(job)
            finally:
                self.status(job)

    def cancel(self, job):
        with self.lock:
            self.status(job)
            self.ledger.cancel(self.account, job)
            return self.status(job)

    def pending(self):
        with self.lock:
            jobs = []
            for job in list(self.controllers):
                if self.status(job)['state'] == 'verified':
                    jobs.append(job)
            return jobs

    def execute(self, job, should_stop=lambda: False):
        with self.lock:
            status = self.status(job)
            if status['state'] != 'verified':
                return status
            try:
                self._active()
            except TransferError:
                return self.cancel(job)
            controller = self._controller(job)
        # The durable claim arbitrates duplicate workers; don't hold the manager
        # lock during provider I/O or block short status/upload calls.
        try:
            return controller.execute(job, should_stop)
        finally:
            self.status(job)
