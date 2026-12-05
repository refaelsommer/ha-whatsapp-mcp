"""Parent polling and ordered shutdown for explicitly enabled maintenance."""
import threading
import time
from cloud_maintenance_gate import MaintenanceError
from media_supervisor import finish_media_children


def wait_managed_backend(backend, controller, publisher, stop, media=None, *, observation=None, standby_requested=None, standby_requests=None, standby_service=None, recovery_service=None, resume_service=None, restarted_workers=None):
    if restarted_workers is not None:
        if (type(restarted_workers) is not RestartedWorkers or restarted_workers.controller is not controller
                or standby_requested is None or resume_service is None):
            raise MaintenanceError('Restart worker owner mismatch')
    if standby_requested is not None and (type(standby_requested) is not threading.Event or observation is None):
        raise MaintenanceError('Standby requires an explicit parent event and observation')
    if standby_requests is not None:
        from cloud_standby_request import ParentStandbyRequests
        if type(standby_requests) is not ParentStandbyRequests or standby_requests.event is not standby_requested:
            raise MaintenanceError('Standby request owner mismatch')
    while backend.poll() is None:
        if stop.is_set(): return 0
        if resume_service is not None:resume_service.check()
        if recovery_service is not None:recovery_service.check()
        if standby_service is not None:standby_service.check()
        controller.check()
        if observation is not None:observation.check()
        if standby_requested is not None and standby_requested.is_set():
            try:
                enter_managed_standby(controller,publisher,media,backend,observation=observation)
                if standby_requests is not None:standby_requests.mark_held()
            except Exception:
                if standby_requests is not None:standby_requests.mark_failed()
                raise
            # Default remains held. Only an explicitly owned one-use reservation
            # may start the configured replacement workers; never replay standby.
            while not stop.is_set():
                if resume_service is not None:resume_service.check()
                if recovery_service is not None:recovery_service.check()
                if standby_service is not None:standby_service.check()
                controller.check();observation.check()
                if stop.is_set():return 0
                if restarted_workers is not None and controller.reserved_start_pending():
                    restarted_workers.start()
                    backend,publisher,media=(restarted_workers.backend,restarted_workers.publisher,restarted_workers.media)
                    # The completed standby intent/event belongs to the prior
                    # worker set. A subsequent maintenance cycle needs new scope.
                    standby_requested=standby_requests=None
                    break
                stop.wait(.25)
            if stop.is_set():return 0
            continue
        if publisher is not None: publisher.check()
        if media is not None:media.check()
        stop.wait(.25)
    return backend.returncode


def finish_managed_children(controller, publisher, media, backend, owner, *, failure_pending=False, observation=None, standby_service=None, recovery_service=None, resume_service=None, restarted_workers=None):
    """Request drain first; stop workers before waiting for controller exit.

    Never release parent media ownership after unconfirmed/unclean cleanup.
    Attempt all cleanup paths even if another child reports failure.
    """
    if restarted_workers is not None:
        if type(restarted_workers) is not RestartedWorkers or restarted_workers.controller is not controller:
            raise MaintenanceError('Restart cleanup owner mismatch')
        if restarted_workers._attempted:
            publisher,media,backend=restarted_workers.publisher,restarted_workers.media,restarted_workers.backend
            failure_pending=failure_pending or restarted_workers.failed
    if controller is None and publisher is None and observation is None and standby_service is None and recovery_service is None and resume_service is None:
        return finish_media_children(media,backend,owner)
    failures=['parent failure'] if failure_pending else []
    # Disable resume admission before drain/worker shutdown. Failure to close
    # retains ownership and prevents a clean worker-completion acknowledgement.
    if resume_service is not None:
        try:resume_service.close()
        except Exception:failures.append('resume listener exit')
    if controller is not None:
        try:controller.request_drain()
        except Exception:failures.append('controller drain')
    if publisher is not None:
        try:
            if not publisher.stop():failures.append('publisher exit')
        except Exception:failures.append('publisher exit')
    try:finish_media_children(media,backend,None,require_clean=True)
    except Exception:failures.append('media/backend exit')
    # Stop root readers before their non-root status owner exits. A failed
    # close must not turn into a clean maintenance acknowledgement or release.
    if recovery_service is not None:
        try:recovery_service.close()
        except Exception:failures.append('recovery listener exit')
    if standby_service is not None:
        try:standby_service.close()
        except Exception:failures.append('standby listener exit')
    if observation is not None:
        try:observation.close()
        except Exception:failures.append('observation exit')
    if controller is not None:
        if not failures:
            try:controller.confirm_workers_stopped()
            except Exception:failures.append('worker confirmation')
        try:
            if not controller.stop():failures.append('controller exit')
        except Exception:failures.append('controller exit')
    if failures:
        raise MaintenanceError('Managed shutdown requires review; ownership not released')
    if owner is not None:owner.close()


def enter_managed_standby(controller, publisher, media, backend, *, observation):
    """Stop owned workers but retain controller, reader and external media owner.

    Trusted parent entry only; not a remote control or automatic lifecycle hook.
    Caller must retain these owners and perform final cleanup on exit/failure.
    Repeated calls cannot restart workers or release admission. A successful
    return is local lifecycle evidence, not a live rollout authorization.
    """
    if controller is None or backend is None or observation is None:
        raise MaintenanceError('Managed standby requires controller, backend and observation')
    failures=[]
    try:
        controller.check()
        observation.check()
        controller.request_drain()
    except Exception:failures.append('admission closure')
    # Attempt all dependent exits even if one reports failure. Never acknowledge
    # runtime completion on a failed drain or unclean child exit.
    if publisher is not None:
        try:
            if publisher.stop() is not True:failures.append('publisher exit')
        except Exception:failures.append('publisher exit')
    try:finish_media_children(media,backend,None,require_clean=True)
    except Exception:failures.append('media/backend exit')
    if failures:raise MaintenanceError('Managed standby requires review; ownership retained')
    try:
        observation.check()
        controller.confirm_workers_stopped()
        controller.hold_stopped_runtime()
        controller.check()
        observation.check()
    except Exception:
        raise MaintenanceError('Managed standby unavailable; ownership retained') from None


class RestartedWorkers:
    """One explicit parent-owned startup attempt; never constructs configuration.

    Factories are trusted local constructors that must retain/reap any process
    they spawn before raising. The parent must retain this object and pass its
    owned handles to ordinary managed cleanup, with failure_pending on failure.
    This checks liveness only, never WhatsApp health or cloud acceptance.
    """
    def __init__(self,controller,backend_factory,*,publisher_factory=None,media_factory=None):
        from maintenance_supervisor import MaintenanceChild
        if (type(controller) is not MaintenanceChild or not callable(backend_factory)
                or any(f is not None and not callable(f) for f in (publisher_factory,media_factory))):
            raise MaintenanceError('Invalid reserved worker factories')
        self.controller=controller
        self._backend_factory,self._publisher_factory,self._media_factory=backend_factory,publisher_factory,media_factory
        self.backend=self.publisher=self.media=None
        self._attempted=False;self.failed=False;self._lock=threading.Lock()

    def start(self):
        with self._lock:
            if self._attempted:raise MaintenanceError('Worker startup already attempted')
            deadline=self.controller.consume_reserved_start()
            self._attempted=True
            try:
                def check():
                    if time.monotonic()>=deadline:raise MaintenanceError('Reserved startup deadline elapsed')
                    self.controller.check()
                check()
                if self._publisher_factory is not None:
                    self.publisher=self._publisher_factory()
                    if self.publisher is None:raise MaintenanceError('Publisher missing')
                    self.publisher.check();check()
                if self._media_factory is not None:
                    self.media=self._media_factory()
                    if self.media is None:raise MaintenanceError('Media worker missing')
                    self.media.check();check()
                self.backend=self._backend_factory()
                if self.backend is None or self.backend.poll() is not None:raise MaintenanceError('Backend unavailable')
                check()
                return self
            except Exception:
                self.failed=True
                # A constructor may have failed after partial work; never claim
                # clean supervision completion even if known workers stop cleanly.
                try:self.controller.request_drain()
                except Exception:pass
                if self.publisher is not None:
                    try:self.publisher.stop()
                    except Exception:pass
                try:finish_media_children(self.media,self.backend,None,require_clean=True)
                except Exception:pass
                raise MaintenanceError('Reserved worker startup failed; ownership requires review') from None
