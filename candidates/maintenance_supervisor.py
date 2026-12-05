"""Explicit controller child ownership; parent integration remains opt-in.

Control commands use a dedicated inherited stdin pipe, not process signals.
No implicit restart, provisioning or release. Opt-in reviewed reservation never
starts a worker or supplies approval. Call check() during parent operation
and stop() only as part of coordinated worker shutdown. Readiness is transport
readiness, never proof of permission or complete maintenance coverage.
"""
import os
from pathlib import Path
import time
import subprocess
import sys
from cloud_maintenance_gate import MaintenanceError, _id, _evidence
from maintenance_daemon import READY,DRAINED,WORKERS_STOPPED,HELD,RESTART_RESERVED,component_roles
from private_child import PrivateChild, _timeout


class MaintenanceChild(PrivateChild):
    def __init__(self, account, uid, gid, *, cloud=False, download=False, media=False,
                 archive=False, publisher=False, startup_timeout=10, status_directory=None, gateway=False, direct_identity=False, directory=None, reviewed_restart=False):
        _id(account)
        if type(reviewed_restart) is not bool:raise MaintenanceError('Invalid reviewed restart option')
        _timeout(startup_timeout,30)
        if any(type(value) is not int or not 0 <= value <= 2147483647 for value in (uid,gid)):
            raise MaintenanceError('Invalid controller process identity')
        if type(direct_identity) is not bool or (direct_identity and (sys.platform!='linux' or os.geteuid()!=0)):
            raise MaintenanceError('Direct child identity unavailable')
        if directory is not None and (type(directory) is not str or not 0<len(directory)<=4096
                or '\0' in directory or not Path(directory).is_absolute() or '..' in Path(directory).parts):
            raise MaintenanceError('Invalid private maintenance directory')
        if status_directory is not None and (type(status_directory) is not str or not 0<len(status_directory)<=4096
                or '\0' in status_directory or not Path(status_directory).is_absolute() or '..' in Path(status_directory).parts):
            raise MaintenanceError('Invalid private status directory')
        if gateway and account!='gateway':raise MaintenanceError('Gateway account binding required')
        component_roles(cloud=cloud,download=download,media=media,archive=archive,publisher=publisher,gateway=gateway)
        flags = {'cloud':cloud,'download':download,'media':media,'archive':archive,'publisher':publisher,'gateway':gateway}
        super().__init__()
        self._drain_confirmed=False
        self._workers_confirmed=False
        self._held_confirmed=False
        self._account=account
        self._reviewed_restart=reviewed_restart
        self._restart_uncertain=False
        self._restart_start_deadline=0
        command = ['su-exec',f'{uid}:{gid}','python3','/maintenance_daemon.py','--account',account,'--drain-timeout','60','--track-runtime','--parent-control']
        identity={}
        if direct_identity:
            command=[sys.executable,str(Path(__file__).with_name('maintenance_daemon.py'))]+command[4:]
            identity=dict(user=uid,group=gid,extra_groups=(),umask=0o077,close_fds=True,cwd='/')
        if directory is not None:command+=['--directory',directory]
        if reviewed_restart:command+=['--reviewed-restart']
        command += ['--'+name for name,enabled in flags.items() if enabled]
        if status_directory is not None:command += ['--status-directory',status_directory]
        try:
            self.process = subprocess.Popen(command, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **identity,
                env={'PATH':os.environ.get('PATH','/usr/local/bin:/usr/bin:/bin'),'PYTHONUNBUFFERED':'1'})
            self._ready(startup_timeout, READY)
        except Exception:
            # No backend should be started after this constructor fails. Reap
            # the child rather than leaving a controller owned by a failed setup.
            if self.process is not None: self.stop(timeout=2)
            raise MaintenanceError('Maintenance controller startup not confirmed') from None

    def request_drain(self,timeout=5):
        """Wait for durable admission closure without terminating the owner."""
        _timeout(timeout,10)
        with self._lock:
            self.check()
            if self._restart_uncertain:raise MaintenanceError('Restart outcome requires review')
            self._restart_start_deadline=0
            if self._drain_confirmed:return
            deadline=time.monotonic()+timeout
            self._input(b'drain\n',deadline)
            self._ready(max(0,deadline-time.monotonic()),DRAINED)
            self._drain_confirmed=True

    def confirm_workers_stopped(self,timeout=5):
        """Call only after all dependent exits were confirmed clean by parent."""
        _timeout(timeout,10)
        with self._lock:
            self.check()
            if self._restart_uncertain:raise MaintenanceError('Restart outcome requires review')
            if not self._drain_confirmed:raise MaintenanceError('Admission closure must be acknowledged first')
            if self._workers_confirmed:return
            deadline=time.monotonic()+timeout
            self._input(b'workers_stopped\n',deadline)
            self._ready(max(0,deadline-time.monotonic()),WORKERS_STOPPED)
            self._workers_confirmed=True

    def hold_stopped_runtime(self,timeout=5):
        """Retain the controller after all parent-owned worker exits were checked."""
        _timeout(timeout,10)
        with self._lock:
            self.check()
            if self._restart_uncertain:raise MaintenanceError('Restart outcome requires review')
            if not self._workers_confirmed:raise MaintenanceError('Worker confirmation required before hold')
            if self._held_confirmed:return
            deadline=time.monotonic()+timeout
            self._input(b'hold\n',deadline)
            self._ready(max(0,deadline-time.monotonic()),HELD)
            self._held_confirmed=True

    def prepare_reviewed_restart(self,maintenance_id,evidence_digest,timeout=5):
        """Trusted parent delivery only; caller owns approval and worker startup."""
        _id(maintenance_id);_evidence(evidence_digest);_timeout(timeout,10)
        with self._lock:
            self.check()
            if self._restart_uncertain:raise MaintenanceError('Restart outcome requires review')
            if not self._reviewed_restart or not self._held_confirmed:
                raise MaintenanceError('Reviewed restart not enabled or held')
            deadline=time.monotonic()+timeout
            # A partial write or lost acknowledgement cannot be replayed using
            # stale held/worker flags. Only clean acknowledgement clears this.
            self._restart_uncertain=True
            self._input(('restart '+maintenance_id+' '+evidence_digest+'\n').encode('ascii'),deadline)
            self._ready(max(0,deadline-time.monotonic()),RESTART_RESERVED)
            self._drain_confirmed=False;self._workers_confirmed=False;self._held_confirmed=False
            self._restart_uncertain=False
            self._restart_start_deadline=time.monotonic()+5

    def reserved_start_pending(self):
        """Parent polling only; expiration is an error, never an implicit retry."""
        with self._lock:
            self.check()
            if self._restart_start_deadline==0:return False
            if (self._restart_uncertain or self._stop_requested or self._drain_confirmed
                    or not time.monotonic()<self._restart_start_deadline):
                raise MaintenanceError('Reserved startup requires review')
            return True

    def consume_reserved_start(self):
        """One parent-owned startup attempt after an acknowledged reservation."""
        with self._lock:
            self.check()
            deadline=self._restart_start_deadline
            if (not self._reviewed_restart or self._restart_uncertain or self._stop_requested
                    or self._drain_confirmed or self._held_confirmed or self._workers_confirmed
                    or not time.monotonic()<deadline):
                raise MaintenanceError('Reserved worker start unavailable')
            self._restart_start_deadline=0
            return deadline

    def inspect_held_cycle(self,timeout=5):
        """Private parent-only identity read, not consent or release evidence."""
        _timeout(timeout,10)
        with self._lock:
            self.check()
            if self._restart_uncertain or not self._reviewed_restart or not self._held_confirmed:
                raise MaintenanceError('Held cycle inspection unavailable')
            deadline=time.monotonic()+timeout
            self._restart_uncertain=True  # A lost response leaves pipe ordering uncertain.
            self._input(b'cycle\n',deadline)
            raw=self._response_line(max(0,deadline-time.monotonic()),147)
            prefix=b'maintenance_cycle '
            if not raw.startswith(prefix):raise MaintenanceError('Held cycle response mismatch')
            try:cycle=_id(raw[len(prefix):].decode('ascii'))
            except Exception:raise MaintenanceError('Held cycle response mismatch') from None
            self._restart_uncertain=False
            return cycle

    def resume_requests(self,profile_digest,runtime_id,control_token,observation_token,authorize):
        """Build a handler for this owned child; starts no listener or workers.

        The parent supplies its independently verified boot/profile identity and
        fresh authorization callback. Every new request reads the actual held
        cycle over the inherited pipe before and after authorization. Controller
        reservation remains conditional on the same cycle and held state.
        """
        from cloud_parent_resume import ParentResumeRequests
        with self._lock:
            self.check()
            if not self._reviewed_restart or self._restart_uncertain:
                raise MaintenanceError('Reviewed restart handler unavailable')
            account=self._account
        def held():
            return dict(account=account,profile_digest=profile_digest,runtime_id=runtime_id,
                maintenance_id=self.inspect_held_cycle(timeout=1),phase='held')
        def reserve(cycle,evidence):
            self.prepare_reviewed_restart(cycle,evidence,timeout=1)
        return ParentResumeRequests(account,profile_digest,runtime_id,control_token,
            observation_token,held,authorize,reserve)

    def stop(self,timeout=45):
        _timeout(timeout,65,zero=True)
        try:return super().stop(timeout)
        finally:
            if self.process is not None:
                for stream in (self.process.stdin,self.process.stdout):
                    if stream is not None:stream.close()
