"""Opt-in gateway lifecycle and root observation ownership; no provisioning."""
from pathlib import Path
import subprocess
from maintenance_supervisor import MaintenanceChild
from cloud_observation_service import open_observation
from cloud_maintenance_gate import MaintenanceError


class GatewayObservation:
    def __init__(self,data_root,artifact):
        root=Path(data_root)
        self.controller=self.observer=None
        self._closed=False
        try:
            self.controller=MaintenanceChild('gateway',65532,65532,gateway=True,direct_identity=True,
                directory=str(root/'cloud-maintenance'),status_directory=str(root/'cloud-maintenance/observation'))
            self.observer=open_observation(root,'gateway',artifact,{})
            self.check()
        except Exception:
            # Construction never silently finishes a ticket on partial startup.
            if self.observer is not None:
                try:self.observer.close()
                except Exception:pass
            if self.controller is not None:
                try:self.controller.stop()
                except Exception:pass
            raise MaintenanceError('Gateway observation startup failed') from None

    def check(self):
        if self._closed:raise MaintenanceError('Gateway observation stopped')
        self.controller.check();self.observer.check()

    @staticmethod
    def _stop_children(children,panel):
        failures=[]
        for child in children:
            try:
                if child.poll() is None:child.terminate()
            except Exception:failures.append('terminate')
        for index,child in enumerate(children):
            try:
                try:code=child.wait(timeout=35 if index==0 else 10)
                except subprocess.TimeoutExpired:
                    failures.append('forced exit')
                    child.kill();code=child.wait(timeout=5)
                if code!=0:failures.append('exit')
            except Exception:failures.append('exit')
        if panel is not None:
            try:
                if not panel.stop(timeout=5):failures.append('panel')
            except Exception:failures.append('panel')
        return failures

    def standby(self,children,panel):
        """Trusted parent transition; retain observer and route certificates.

        No network action exposes this method. Caller must not start new route
        workers and must keep this owner alive until final cleanup.
        """
        self.check()
        failures=[]
        try:self.controller.request_drain()
        except Exception:failures.append('drain')
        failures.extend(self._stop_children(children,panel))
        if failures:raise MaintenanceError('Gateway standby requires review')
        try:
            self.observer.check()
            self.controller.confirm_workers_stopped()
            self.controller.hold_stopped_runtime()
            self.check()
        except Exception:raise MaintenanceError('Gateway standby unavailable') from None

    def close(self,children,panel,certificates,*,failure_pending=False,standby_service=None,recovery_service=None):
        """Attempt every shutdown; acknowledge only confirmed clean exits.

        A forced or failed child exit preserves durable uncertainty. This does
        not reconcile downstream sends or prove per-request gateway coverage.
        """
        if self._closed:return
        failures=['parent'] if failure_pending else []
        try:self.controller.request_drain()
        except Exception:failures.append('drain')
        failures.extend(self._stop_children(children,panel))
        if recovery_service is not None:
            try:recovery_service.close()
            except Exception:failures.append('recovery listener')
        if standby_service is not None:
            try:standby_service.close()
            except Exception:failures.append('standby listener')
        try:self.observer.close()
        except Exception:failures.append('observer')
        if not failures:
            try:self.controller.confirm_workers_stopped()
            except Exception:failures.append('confirmation')
        try:
            if not self.controller.stop():failures.append('controller')
        except Exception:failures.append('controller')
        # Do not explicitly remove route resources after an unresolved exit.
        if not failures:
            try:certificates.cleanup()
            except Exception:failures.append('certificates')
        if failures:raise MaintenanceError('Gateway shutdown requires review')
        self._closed=True
