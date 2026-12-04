"""Explicit private maintenance controller process; no implicit HA activation.

Readiness means configured sockets are serving, not permission to resume work.
No initialization, credential creation, release, reconciliation or admin network
interface. Parent must coordinate worker drain before terminating this process.
"""
import argparse
import math
import signal
import sys
import threading

from cloud_maintenance_gate import MaintenanceError
from cloud_maintenance_provision import open_controller

READY = 'maintenance_controller_ready'
DRAINED = 'maintenance_admission_closed'


def component_roles(*, cloud=False, download=False, media=False, archive=False, publisher=False):
    values = (cloud, download, media, archive, publisher)
    if (any(type(value) is not bool for value in values)
            or (download and not cloud) or (archive and not media)):
        raise MaintenanceError('Invalid maintenance process profile')
    roles = {'legacy': ['original'], 'http': ['download']}
    if cloud: roles['cloud'] = ['original', 'download'] if download else ['original']
    if media: roles['media'] = ['upload', 'provider', 'reconciliation'] if archive else ['upload', 'provider']
    if publisher: roles['publisher'] = ['invocation']
    return roles


def run(directory, account, components, stop, ready, *, drain_timeout=30, recover_stale=False,
        drain_requested=None,drained=None):
    if type(drain_timeout) not in (int, float) or not math.isfinite(drain_timeout) or not 0 <= drain_timeout <= 60:
        raise MaintenanceError('Invalid maintenance drain deadline')
    controller = open_controller(directory, account, components, recover_stale=recover_stale)
    try:
        ready()
        if drain_requested is None:stop.wait()
        else:
            while not stop.wait(.05):
                if drain_requested.is_set():
                    drain_requested.clear()
                    controller.begin_drain()
                    drained()
    finally:
        drained = controller.close(drain_timeout)
    # If work cannot drain, do not rewrite outcomes or release admission. Process
    # exit leaves durable work for review; stale sockets are not auto-replaced.
    return 0 if drained else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--account', required=True)
    parser.add_argument('--directory', default='/data/cloud-maintenance')
    for capability in ('cloud', 'download', 'media', 'archive', 'publisher'):
        parser.add_argument('--'+capability, action='store_true')
    parser.add_argument('--drain-timeout', type=float, default=30)
    parser.add_argument('--recover-stale', action='store_true', help='Explicitly recover refused private sockets only while admission is closed')
    args = parser.parse_args()
    stop = threading.Event();drain_requested=threading.Event()
    for event in (signal.SIGTERM, signal.SIGINT):
        signal.signal(event, lambda *_: stop.set())
    signal.signal(signal.SIGUSR1,lambda *_:drain_requested.set())
    try:
        roles = component_roles(cloud=args.cloud, download=args.download,
            media=args.media, archive=args.archive, publisher=args.publisher)
        result = run(args.directory, args.account, roles, stop,
            lambda: print(READY, flush=True), drain_timeout=args.drain_timeout, recover_stale=args.recover_stale,
            drain_requested=drain_requested,drained=lambda:print(DRAINED,flush=True))
        if result:
            print('Maintenance controller stopped with unresolved work; review required.', file=sys.stderr, flush=True)
        return result
    except Exception:
        print('Maintenance controller unavailable; admission is not confirmed.', file=sys.stderr, flush=True)
        return 1


if __name__ == '__main__': raise SystemExit(main())
