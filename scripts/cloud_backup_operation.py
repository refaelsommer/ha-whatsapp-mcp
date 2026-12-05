"""Owned asynchronous backup review; no discovery, grant creation or rollout.

Only trusted startup supplies backup credentials and an approved source. Public
status exposes neither credentials nor the private integrity record. Restart
requires a new explicit start; no worker or successful record is reconstructed.
"""
import copy
import threading

from cloud_approved_recovery import ApprovedRecoveryCollection
from cloud_backup_acquisition import acquire_approved_backup_review, recheck_approved_backup_review, recheck_backup_metadata
from cloud_rollout_consent import RolloutConsent
from cloud_rollout_executor import MaintenanceApproval


class ApprovedBackupOperation:
    def __init__(self, source, consent, approval, *, token, backup_slug, bindings,
                 directory, location, created_after, created_before, password):
        if (type(source) is not ApprovedRecoveryCollection
                or type(consent) is not RolloutConsent
                or type(approval) is not MaintenanceApproval
                or approval.plan_fingerprint != consent.journal.fingerprint
                or backup_slug != approval.recovery_reference
                or any(sender.consent is not consent or sender.approval != approval
                       for sender in source._dispatches.values())):
            raise ValueError('Backup operation bindings unavailable')
        expected = {role:dict(slug=value['slug'],
                    version=consent.journal.spec['snapshot']['components'][role]['installed_version'])
                    for role,value in consent.journal.spec['bindings'].items()}
        if bindings != expected or any(row['version'] is None for row in expected.values()):
            raise ValueError('Backup operation must cover the reviewed installed components')
        self.source, self.consent, self.approval = source, consent, approval
        self._arguments = dict(token=token, backup_slug=backup_slug,
            bindings=copy.deepcopy(bindings), directory=directory, location=location,
            created_after=created_after, created_before=created_before, password=password)
        self._lock = threading.Lock()
        self._drained = threading.Condition(self._lock)
        self._rechecking = False
        self._selection = copy.deepcopy(dict(backup_slug=backup_slug,bindings=bindings,
            location=location,created_after=created_after,created_before=created_before))
        self._stop = threading.Event()
        self._finished = threading.Event()
        self._worker = self._monitor = None
        self._state = 'idle'
        self._closed = False
        self._record = None

    def _active(self):
        # Consent may block on the journal while shutdown/monitor failure sets
        # cancellation. Recheck after that read before permitting acquisition.
        return (not self._stop.is_set() and self.consent.is_active(self.approval)
                and not self._stop.is_set())

    def start(self):
        # Never acquire the journal/consent lock while holding our lock: the HA
        # controller can call start/status while already owning the journal.
        if not self._active():raise ValueError('Backup review approval inactive')
        with self.consent.journal.lock:
            if any(row['state']!='pending' for row in self.consent.journal.status()['components']):
                raise ValueError('Backup review requires the unchanged installation proposal')
        with self._lock:
            if self._closed:raise ValueError('Backup review is closed')
            if self._state != 'idle':return self._report()
            self._state = 'running'
            try:
                self._worker = threading.Thread(target=self._run, name='wa-backup-review')
                self._monitor = threading.Thread(target=self._watch, name='wa-backup-consent')
                self._worker.start()
                self._monitor.start()
            except Exception:
                self._stop.set()
                self._state = 'failed'
                if self._worker is None or self._worker.ident is None:
                    self._arguments = None
                    self._finished.set()
                raise ValueError('Backup review could not start') from None
            return self._report()

    def _watch(self):
        try:
            while not self._finished.wait(0.1):
                if not self._active():
                    self._stop.set()
                    return
        except BaseException:
            # A failed watchdog must cancel acquisition, never leave it running
            # without consent monitoring or report private exception details.
            self._stop.set()

    def _run(self):
        record = None
        try:
            if not self._active():raise ValueError()
            record = acquire_approved_backup_review(source=self.source,
                stop=self._stop, **self._arguments)
            if (not self._active() or type(record) is not dict
                    or record.get('result') != 'backup_copy_read_verified'
                    or record.get('temporary_copy_removed') is not True
                    or record.get('execution_authorized') is not False
                    or record.get('recovery_verified') is not False):raise ValueError()
            record = copy.deepcopy(record)
            state = 'verified_copy'
        except BaseException:
            # This is an owned worker, not the caller's control thread. Even an
            # abrupt worker exit must publish completion and drain its watcher.
            record = None
            state = 'cancelled' if self._stop.is_set() else 'failed'
        finally:
            with self._lock:
                if self._stop.is_set():record, state = None, 'cancelled'
                self._record, self._state = record, state
                # Retain no operation-owned credential/password references once
                # the bounded acquisition and its staging cleanup have returned.
                self._arguments = None
            self._finished.set()

    def _report(self):
        return dict(state=self._state, execution_authorized=False,
                    recovery_verified=False, restart_requires_review=True)

    def status(self):
        with self._lock:return self._report()

    def private_record(self):
        """Trusted future preflight only; historical evidence, never authority."""
        if not self._active():raise ValueError('Backup review approval inactive')
        with self._lock:
            if self._closed or self._state != 'verified_copy' or self._record is None:
                raise ValueError('Verified backup copy unavailable')
            return copy.deepcopy(self._record)

    def recheck(self, token):
        """Trusted preflight continuity read with separately supplied credentials.

        No browser tool exposes this method. The original selected backup and
        installation bindings cannot be replaced. It checks metadata and held
        sources, not archive bytes; its result never authorizes an update.
        """
        return self._recheck(token,metadata_only=False)

    def recheck_metadata(self, token):
        """Check only the original selected backup; current holds are separate.

        Valid after parent replacement, but insufficient for rollout preflight.
        Shares consent, concurrency and shutdown handling with full recheck.
        """
        return self._recheck(token,metadata_only=True)

    def _recheck(self, token, *, metadata_only):
        if not self._active():raise ValueError('Backup review approval inactive')
        with self._lock:
            if (self._closed or self._rechecking or self._state!='verified_copy'
                    or self._record is None):raise ValueError('Backup continuity unavailable')
            self._rechecking = True
            record=copy.deepcopy(self._record)
            selected=copy.deepcopy(self._selection)
        try:
            if metadata_only:
                result=recheck_backup_metadata(token,record=record,clock=self.consent.clock,**selected)
            else:
                result=recheck_approved_backup_review(token,source=self.source,record=record,
                    clock=self.consent.clock,**selected)
            if not self._active():raise ValueError()
            with self._lock:
                if self._closed:raise ValueError()
                return result
        except Exception:
            raise ValueError('Backup continuity unavailable or changed') from None
        finally:
            with self._drained:
                self._rechecking=False
                self._drained.notify_all()

    def close(self):
        """Call outside the journal lock, before closing the journal/source.

        Cancellation is cooperative. Do not claim storage cleanup or close its
        owners before the real acquisition thread has returned.
        """
        with self._lock:
            self._closed = True
            self._stop.set()
            threads = (self._worker, self._monitor)
        for thread in threads:
            if thread is not None and thread.ident is not None:thread.join()
        with self._drained:
            while self._rechecking:self._drained.wait()
            self._record = self._arguments = None
