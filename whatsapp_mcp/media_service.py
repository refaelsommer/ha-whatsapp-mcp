"""Account-local coordinator lifecycle; opt-in, not installed by HA entrypoint.

The supervisor provisions a private root and starts Go's private provider first.
An undrained close leaves ledger/payload handles open until completion or process
termination, preserving restart reconciliation instead of racing an active send.
"""
import os
from pathlib import Path
import stat
import time

from media_admission import MediaAdmissionPolicy
from media_controller import MediaController, MediaGrant
from media_manager import MediaManager
from media_ledger import MediaLedger, TransferError
from media_payload import PayloadPool
from media_provider import LocalWhatsAppProvider, AdmissionWhatsAppProvider
from media_rpc import MediaSocket
from media_workers import MediaWorkers
from media_upload_maintenance import MaintainedUploads


class MediaService:
    def __init__(self, root, grant, quota, reserve=64*1024*1024, *, protocol='v1', maintenance=None):
        if ((protocol == 'v1' and not isinstance(grant, MediaGrant))
                or (protocol == 'v2' and not isinstance(grant, MediaAdmissionPolicy))
                or protocol not in ('v1', 'v2')):
            raise TransferError('Media service protocol and scope mismatch')
        if maintenance is not None and (type(maintenance) is not dict or set(maintenance) != {'upload','provider'}
                or any(not callable(getattr(p, name, None)) for p in maintenance.values() for name in ('admit','finish'))
                or maintenance['upload'] is maintenance['provider']):
            raise TransferError('Separate upload/provider maintenance participants required')
        self.maintenance = dict(maintenance) if maintenance is not None else None
        root = Path(root)
        info = root.lstat()
        if (not root.is_absolute() or not stat.S_ISDIR(info.st_mode)
                or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700):
            raise TransferError('Private media service directory required')
        self.ledger = self.payloads = self.listener = self.workers = self.controller = None
        self.drive = None
        self.closed = self.started = False
        try:
            provider = (AdmissionWhatsAppProvider(root/'provider.sock', grant) if protocol == 'v2'
                        else LocalWhatsAppProvider(root/'provider.sock'))
            self.ledger = MediaLedger(root/'ledger')
            self.payloads = PayloadPool(root, quota, reserve=reserve, reserve_storage=(protocol == 'v2'))
            if protocol == 'v2':
                self.controller = MediaManager(grant, self.ledger, self.payloads, provider,
                    upload_maintenance=self.maintenance['upload'] if self.maintenance else None)
            else:
                self.controller = MediaController(grant, self.ledger, self.payloads, provider)
                if self.maintenance:
                    self.controller = MaintainedUploads(self.controller, self.maintenance['upload'])
            self.workers = MediaWorkers([self.controller],
                maintenance={grant.account:self.maintenance['provider']} if self.maintenance else None)
            self.listener = MediaSocket(root/'rpc.sock', self.controller, protocol=protocol)
            if protocol == 'v2' and (root/'drive.json').is_file():
                from media_drive import DriveJobs
                self.drive = DriveJobs(root, self.controller)
                self.listener.server.rpc.drive = self.drive
        except Exception:
            self.close()
            raise TransferError('Media service configuration unavailable') from None

    def start(self):
        if self.closed or self.started:
            raise TransferError('Media service cannot restart in place')
        self.started = True
        try:
            self.workers.start()
            self.listener.start()
        except Exception:
            self.close()
            raise TransferError('Media service startup failed') from None

    @property
    def healthy(self):
        return (self.started and not self.closed and self.listener is not None
                and self.listener.thread is not None and self.listener.thread.is_alive()
                and self.workers.healthy)

    def close(self, timeout=30):
        if self.closed:
            return True
        # Stop admission before requesting a worker drain. Repeated calls may
        # complete a previously undrained shutdown, but never reopen admission.
        if self.listener is not None:
            self.listener.close()
            self.listener = None
        deadline = time.monotonic() + timeout
        workers_drained = self.workers is None or self.workers.stop(timeout)
        drive_drained = self.drive is None or self.drive.close(max(0, deadline - time.monotonic()))
        if not workers_drained or not drive_drained:
            return False
        if self.maintenance and self.controller is not None and not self.controller.close_staging():
            return False
        if self.payloads is not None:
            self.payloads.close()
        if self.ledger is not None:
            self.ledger.close()
        self.closed = True
        return True
