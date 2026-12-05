"""Explicit private maintenance controller process; no implicit HA activation.

Readiness means configured sockets are serving, not permission to resume work.
No initialization, credential creation, automatic release, reconciliation or admin
network interface. Reviewed restart reservation requires explicit opt-in and a
trusted parent command; it starts no workers. Tracked runtime requires an inherited parent pipe; SIGUSR1/SIGUSR2
cannot acknowledge drain or completion in that mode. Parent must coordinate
worker drain before terminating this process.
"""
import argparse
import math
import os
import stat
import signal
import sys
import time

from cloud_maintenance_gate import MaintenanceError, _id, _evidence
from cloud_maintenance_provision import open_controller
from cloud_maintenance_status_config import open_status


class _SignalFlag:
    """Main-thread signal flag: handlers must not acquire Event condition locks.

    A signal can interrupt Event.wait/clear while its non-reentrant lock is held.
    Calling Event.set from that handler can then deadlock graceful shutdown.
    This flag is private to the daemon main thread; waits poll at most 50 ms.
    """
    def __init__(self):self._requested=False
    def set(self):self._requested=True
    def clear(self):self._requested=False
    def is_set(self):return self._requested
    def wait(self,timeout=None):
        deadline=None if timeout is None else time.monotonic()+max(0,timeout)
        while not self._requested:
            remaining=.05 if deadline is None else deadline-time.monotonic()
            if remaining<=0:return False
            time.sleep(min(.05,remaining))
        return True

READY = 'maintenance_controller_ready'
DRAINED = 'maintenance_admission_closed'
WORKERS_STOPPED = 'maintenance_workers_stopped'
HELD = 'maintenance_runtime_held'
RESTART_RESERVED = 'maintenance_restart_reserved'


def parent_commands(fd, *, reviewed_restart=False):
    """Bounded inherited pipe; no network listener or signal-based completion.

    The launcher retains the sole intended writer and closes unrelated descriptors
    when spawning children. This is not isolation from a compromised same-UID
    process with OS debugging access; that remains a deployment trust boundary.
    """
    if type(reviewed_restart) is not bool or type(fd) is not int or fd < 0 or not stat.S_ISFIFO(os.fstat(fd).st_mode):
        raise MaintenanceError('Private parent control pipe required')
    os.set_blocking(fd,False)
    pending=bytearray()
    stage=0
    def read():
        nonlocal stage
        limit=202 if reviewed_restart else 32
        try:chunk=os.read(fd,limit+1)
        except BlockingIOError:return None
        if not chunk:raise MaintenanceError('Parent control channel closed')
        pending.extend(chunk)
        if len(pending)>limit:raise MaintenanceError('Invalid parent control command')
        if b'\n' not in pending:return None
        raw=bytes(pending);pending.clear()
        if reviewed_restart and raw==b'cycle\n':
            if stage!=3:raise MaintenanceError('Held cycle inspection out of order')
            return 'cycle'
        if reviewed_restart and raw.startswith(b'restart '):
            try:
                parts=raw[:-1].decode('ascii').split(' ')
                if stage!=3 or len(parts)!=3 or not raw.endswith(b'\n'):raise ValueError()
                _id(parts[1]);_evidence(parts[2])
            except Exception:raise MaintenanceError('Invalid reviewed restart command') from None
            stage=0
            return tuple(parts)
        # The parent waits for acknowledgement before sending the next command.
        if raw not in (b'drain\n',b'workers_stopped\n',b'hold\n'):
            raise MaintenanceError('Invalid parent control command')
        allowed={0:(b'drain\n',),1:(b'drain\n',b'workers_stopped\n'),2:(b'hold\n',),3:()}
        if raw not in allowed[stage]:
            raise MaintenanceError('Parent control command out of order')
        stage={b'drain\n':1,b'workers_stopped\n':2,b'hold\n':3}[raw]
        return raw[:-1].decode('ascii')
    return read


def component_roles(*, cloud=False, download=False, media=False, archive=False, publisher=False, gateway=False):
    values = (cloud, download, media, archive, publisher, gateway)
    if (any(type(value) is not bool for value in values)
            or (download and not cloud) or (archive and not media)):
        raise MaintenanceError('Invalid maintenance process profile')
    if gateway:
        if any((cloud,download,media,archive,publisher)):
            raise MaintenanceError('Gateway lifecycle profile cannot include account participants')
        return {}
    roles = {'legacy': ['original'], 'http': ['download']}
    if cloud: roles['cloud'] = ['original', 'download'] if download else ['original']
    if media: roles['media'] = ['upload', 'provider', 'reconciliation'] if archive else ['upload', 'provider']
    if publisher: roles['publisher'] = ['invocation']
    return roles


def run(directory, account, components, stop, ready, *, drain_timeout=30, recover_stale=False,
        drain_requested=None,drained=None,track_runtime=False,workers_stopped=None,confirmed=None,
        status_directory=None,control=None,held=None,restart_reserved=None,held_cycle=None):
    if type(drain_timeout) not in (int, float) or not math.isfinite(drain_timeout) or not 0 <= drain_timeout <= 60:
        raise MaintenanceError('Invalid maintenance drain deadline')
    if type(track_runtime) is not bool or (track_runtime and
            (drain_requested is None or workers_stopped is None or not callable(confirmed))):
        raise MaintenanceError('Invalid supervision confirmation channel')
    if control is not None and (not callable(control) or not callable(held) or not track_runtime):
        raise MaintenanceError('Invalid parent control channel')
    if restart_reserved is not None and (control is None or not callable(restart_reserved)):
        raise MaintenanceError('Invalid reviewed restart acknowledgement')
    if held_cycle is not None and (restart_reserved is None or not callable(held_cycle)):
        raise MaintenanceError('Invalid held cycle response')
    controller = open_controller(directory, account, components, recover_stale=recover_stale)
    status=None
    try:
        if status_directory is not None:status=open_status(status_directory,account,controller.gate)
        if track_runtime:controller.begin_supervision()
        ready()
        if drain_requested is None:stop.wait()
        else:
            while not stop.wait(.05):
                command=control() if control is not None else None
                if type(command) is tuple:
                    if len(command)!=3 or command[0]!='restart' or restart_reserved is None:
                        raise MaintenanceError('Reviewed restart not enabled')
                    controller.prepare_reviewed_restart(command[1],command[2])
                    restart_reserved()
                elif command=='cycle':
                    state=controller.status()
                    if held_cycle is None or state['phase']!='held' or state['active'] or state['unknown']:
                        raise MaintenanceError('Held cycle unavailable')
                    held_cycle(_id(state['maintenance_id']))
                elif command=='drain':drain_requested.set()
                elif command=='workers_stopped':workers_stopped.set()
                elif command=='hold':
                    controller.hold_stopped_runtime()
                    held()
                if drain_requested.is_set():
                    drain_requested.clear()
                    controller.begin_drain()
                    drained()
                if track_runtime and workers_stopped.is_set():
                    workers_stopped.clear()
                    controller.confirm_workers_stopped()
                    confirmed()
    finally:
        # Close read-only requests before releasing their existing gate owner.
        # A failed status shutdown must not be reported as clean controller exit.
        if status is not None:status.close()
        # Tracked parent shutdown either confirmed every dependent stopped or
        # cannot become clean by waiting. Never auto-finish its runtime ticket.
        drained = controller.close(0 if track_runtime else drain_timeout)
    # If work cannot drain, do not rewrite outcomes or release admission. Process
    # exit leaves durable work for review; stale sockets are not auto-replaced.
    return 0 if drained else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--account', required=True)
    parser.add_argument('--directory', default='/data/cloud-maintenance')
    for capability in ('cloud', 'download', 'media', 'archive', 'publisher'):
        parser.add_argument('--'+capability, action='store_true')
    parser.add_argument('--gateway',action='store_true',help='Gateway lifecycle ownership only; no request admission coverage')
    parser.add_argument('--drain-timeout', type=float, default=30)
    parser.add_argument('--recover-stale', action='store_true', help='Explicitly recover refused private sockets only while admission is closed')
    parser.add_argument('--track-runtime',action='store_true')
    parser.add_argument('--parent-control',action='store_true',help='Read ordered parent commands from inherited stdin pipe')
    parser.add_argument('--reviewed-restart',action='store_true',help='Opt into trusted inherited-pipe reviewed restart reservation; never starts workers')
    parser.add_argument('--status-directory',default=None,help='Explicit pre-provisioned private read-only status directory')
    args = parser.parse_args()
    stop = _SignalFlag();drain_requested=_SignalFlag();workers_stopped=_SignalFlag()
    for event in (signal.SIGTERM, signal.SIGINT):
        signal.signal(event, lambda *_: stop.set())
    signal.signal(signal.SIGUSR1,signal.SIG_IGN if args.parent_control else lambda *_:drain_requested.set())
    signal.signal(signal.SIGUSR2,signal.SIG_IGN if args.parent_control else lambda *_:workers_stopped.set())
    try:
        if args.track_runtime is not args.parent_control:
            raise MaintenanceError('Tracked runtime requires private parent control')
        if args.reviewed_restart and not args.parent_control:raise MaintenanceError('Reviewed restart requires parent control')
        control=parent_commands(sys.stdin.fileno(),reviewed_restart=args.reviewed_restart) if args.parent_control else None
        if args.gateway and args.account!='gateway':raise MaintenanceError('Gateway account binding required')
        roles = component_roles(cloud=args.cloud, download=args.download,
            media=args.media, archive=args.archive, publisher=args.publisher, gateway=args.gateway)
        result = run(args.directory, args.account, roles, stop,
            lambda: print(READY, flush=True), drain_timeout=args.drain_timeout, recover_stale=args.recover_stale,
            drain_requested=drain_requested,drained=lambda:print(DRAINED,flush=True),
            track_runtime=args.track_runtime,workers_stopped=workers_stopped,
            confirmed=lambda:print(WORKERS_STOPPED,flush=True),status_directory=args.status_directory,control=control,held=lambda:print(HELD,flush=True),
            restart_reserved=(lambda:print(RESTART_RESERVED,flush=True)) if args.reviewed_restart else None,
            held_cycle=(lambda cycle:print('maintenance_cycle '+cycle,flush=True)) if args.reviewed_restart else None)
        if result:
            print('Maintenance controller stopped with unresolved work; review required.', file=sys.stderr, flush=True)
        return result
    except Exception:
        print('Maintenance controller unavailable; admission is not confirmed.', file=sys.stderr, flush=True)
        return 1


if __name__ == '__main__': raise SystemExit(main())
