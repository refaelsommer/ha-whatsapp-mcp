"""Unprivileged account media process; supervisor supplies fixed account/root."""
import argparse
from pathlib import Path
import signal
import sys
import threading
import time

from media_config import load_configured_media
from media_provider import LocalWhatsAppProvider
from media_service import MediaService


def run(directory, account, stop, ready=lambda: None, startup_timeout=15, archive_enabled=False, maintenance_directory=None):
    maintenance = None
    if maintenance_directory is not None:
        from cloud_maintenance_config import load_participants
        roles = ('upload','provider','reconciliation') if archive_enabled else ('upload','provider')
        maintenance = load_participants(maintenance_directory, account, roles)
    configuration=load_configured_media(directory,account)
    deadline=time.monotonic()+startup_timeout
    while not stop.is_set():
        try:
            LocalWhatsAppProvider(Path(directory)/'provider.sock')
            break
        except (ValueError,OSError):
            if time.monotonic()>=deadline:
                raise RuntimeError('Media provider startup timed out') from None
            stop.wait(0.05)
    if stop.is_set():return 0
    service=MediaService(directory,configuration.scope,configuration.quota,reserve=configuration.reserve,protocol=configuration.protocol,
        maintenance={key:maintenance[key] for key in ('upload','provider')} if maintenance else None)
    try:
        service.start();ready()
        archive = None
        if archive_enabled:
            try:
                from media_reconciliation_worker import ArchiveReconciliationAttempts
                archive = ArchiveReconciliationAttempts(directory, account, service.ledger,
                    maintenance=maintenance['reconciliation'] if maintenance else None)
            except (ValueError, OSError):
                print('Archive reconciliation unavailable; existing media service retained.', flush=True)
        while not stop.wait(0.25):
            if not service.healthy:
                raise RuntimeError('Media coordinator unhealthy')
            if archive is not None:
                archive.tick()
        return 0
    finally:
        if not service.close(timeout=30):
            # Process exit releases payload descriptors. The ledger retains the
            # dispatch claim so next startup reports unknown instead of replay.
            raise RuntimeError('Media coordinator stopped with an uncertain send')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--account',required=True)
    parser.add_argument('--directory',default='/data/cloud-media')
    parser.add_argument('--archive-reconcile', action='store_true')
    parser.add_argument('--maintenance', action='store_true', help='Require pre-provisioned local maintenance participation')
    args=parser.parse_args()
    stop=threading.Event()
    for event in (signal.SIGTERM,signal.SIGINT):
        signal.signal(event,lambda *_:stop.set())
    try:
        return run(args.directory,args.account,stop,archive_enabled=args.archive_reconcile,
                   maintenance_directory='/data/cloud-maintenance/media' if args.maintenance else None)
    except Exception:
        print('Media coordinator stopped; inspect job status before retrying.',file=sys.stderr,flush=True)
        return 1


if __name__=='__main__':raise SystemExit(main())
