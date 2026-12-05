"""Compose exact-copy review/download/verification with private crash cleanup.

Trusted operator code supplies every binding and secret. No credential discovery,
restore, live grant, MCP exposure or claim of usable recovery is provided here.
"""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import stat
import uuid
import threading

from cloud_backup_review import collect_backup_review
from cloud_backup_worker import verify_backup_in_worker
from cloud_backup_archive import _required_files, _required_directories
from cloud_directory_metadata import verify_file_parents
from supervisor_transport import SupervisorBackupReviewTransport
from supervisor_backup_download import SupervisorBackupDownloadTransport


class BackupAcquisitionError(ValueError):
    pass


_LOCK = '.backup-review.lock'
_TEMP = re.compile(r'\.backup-review-[a-f0-9]{32}\.tar')


def _private_file(info):
    return (stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
            and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1)


@contextmanager
def _locked_backup_directory(directory):
    """Exclusive dedicated directory; reap only validated reserved stale files.

    Caller owns the directory (0700). Keep the small lock file permanently so
    simultaneous callers never lock different inodes. SIGKILL cleanup occurs on
    next entry, not at crash time. No secure-erasure or power-loss claim.
    """
    root_fd = lock_fd = None
    locked = False
    try:
        root = Path(directory)
        if not root.is_absolute() or root != root.resolve(strict=True):
            raise ValueError()
        root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        info = os.fstat(root_fd)
        if (info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700
                or not stat.S_ISDIR(info.st_mode)):
            raise ValueError()
        def check_root():
            current = root.lstat()
            if ((current.st_dev, current.st_ino) != (info.st_dev, info.st_ino)
                    or not stat.S_ISDIR(current.st_mode) or current.st_uid != os.geteuid()
                    or stat.S_IMODE(current.st_mode) != 0o700):
                raise ValueError()
        lock_fd = os.open(_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=root_fd)
        lock_info = os.fstat(lock_fd)
        if not _private_file(lock_info):
            raise ValueError()
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        locked = True
        current_lock = os.stat(_LOCK, dir_fd=root_fd, follow_symlinks=False)
        if (current_lock.st_dev, current_lock.st_ino) != (lock_info.st_dev, lock_info.st_ino):
            raise ValueError()
        entries = os.listdir(root_fd)
        if len(entries) > 128:
            raise ValueError()
        stale = []
        for entry in entries:
            if entry == _LOCK:
                continue
            if not _TEMP.fullmatch(entry) or not _private_file(os.stat(entry, dir_fd=root_fd, follow_symlinks=False)):
                raise ValueError()
            stale.append(entry)
        check_root()
        for entry in stale:
            os.unlink(entry, dir_fd=root_fd)
        os.fsync(root_fd)
        yield root, root_fd, check_root, len(stale)
        check_root()
    finally:
        try:
            if lock_fd is not None:
                try:
                    if locked:
                        fcntl.flock(lock_fd, fcntl.LOCK_UN)
                finally:
                    os.close(lock_fd)
        finally:
            if root_fd is not None:
                os.close(root_fd)


def reconcile_backup_staging(directory):
    """Startup-only namespace cleanup: no archive creation, credentials or network."""
    try:
        with _locked_backup_directory(directory) as (_, _, check_root, removed):
            check_root()
        return dict(result='backup_staging_reconciled', removed_copies=removed,
                    recovery_verified=False, execution_authorized=False)
    except Exception:
        raise BackupAcquisitionError('Backup staging reconciliation unavailable') from None


@contextmanager
def private_backup_stage(directory):
    """Hold exclusive ownership through all work and temporary-copy cleanup."""
    with _locked_backup_directory(directory) as (root, root_fd, check_root, _):
        name = '.backup-review-' + uuid.uuid4().hex + '.tar'
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=root_fd)
        try:
            with os.fdopen(fd, 'wb') as sink:
                check_root()
                yield root / name, sink
                check_root()
        finally:
            os.unlink(name, dir_fd=root_fd)
            os.fsync(root_fd)


def acquire_backup_review(token, backup_slug, bindings, *, directory, location,
                          created_after, created_before, password,required_files=None,source_manifest=None,stop=None,require_data_coverage=False,source_snapshot=None):
    """Read one explicitly selected protected copy and return evidence after cleanup.

    Requires operator-approved backup-read/key access. Internal HTTP and a hash
    do not authenticate the server; trusted provisioning remains a separate gate.
    Normal errors are redacted, and no result returns until staging is removed.
    Optional source_manifest is a trusted bounded fresh provider, never request
    data. It brackets acquisition with matching source contents/absences. Source
    authentication, approved cycle continuity and complete inventory are separate
    gates: byte stability alone cannot certify recovery or authorize changes.
    """
    try:
        if stop is not None and type(stop) is not threading.Event:raise ValueError()
        def check():
            if stop is not None and stop.is_set():raise ValueError()
        check()
        if type(require_data_coverage) is not bool:raise ValueError()
        if type(password) is not str or not 0 < len(password) <= 4096:
            raise ValueError()
        # Freeze caller bindings; neither network activity nor callbacks may
        # substitute a different account/version between review and verification.
        import copy
        bound = copy.deepcopy(bindings)
        if source_manifest is not None and (not callable(source_manifest) or required_files is not None):raise ValueError()
        if source_snapshot is not None and (not callable(source_snapshot) or source_manifest is not None
                or required_files is not None or require_data_coverage is not True):raise ValueError()
        def read_snapshot():
            value=source_snapshot()
            if type(value) is not dict or set(value)!={'required_files','required_directories'}:raise ValueError()
            files=_required_files(value['required_files']);dirs=_required_directories(value['required_directories'])
            if files is None or dirs is None:raise ValueError()
            for role in files:verify_file_parents(files[role],dirs[role])
            return dict(required_files=files,required_directories=dirs)
        # The trusted provider must perform bounded fresh source collection. A
        # caller-selected JSON manifest is never silently treated as live state.
        snapshot=read_snapshot() if source_snapshot is not None else None
        directories=None if snapshot is None else snapshot['required_directories']
        required=snapshot['required_files'] if snapshot is not None else _required_files(source_manifest() if source_manifest is not None else required_files)
        if (source_manifest is not None or require_data_coverage) and required is None:raise ValueError()
        check()
        metadata_io = SupervisorBackupReviewTransport(token, backup_slug)
        def review():
            return collect_backup_review(metadata_io, backup_slug, bound, location=location,
                created_after=created_after, created_before=created_before)
        with private_backup_stage(directory) as (path, sink):
            check()
            before = review()
            check()
            if before['protected'] is not True:
                raise ValueError()
            transport = SupervisorBackupDownloadTransport(token, backup_slug,
                location=location, expected_size=before['size_bytes'])
            copied = transport.download_to(sink, **({'stop':stop} if stop is not None else {}))
            check()
            sink.flush()
            os.fsync(sink.fileno())
            verified = verify_backup_in_worker(path, backup_slug, bound,
                copied['archive_sha256'], password=password,required_files=required,require_data_coverage=require_data_coverage,**({'required_directories':directories} if directories is not None else {}),**({'stop':stop} if stop is not None else {}))
            check()
            after = review()
            check()
            if source_manifest is not None and _required_files(source_manifest())!=required:raise ValueError()
            if source_snapshot is not None and read_snapshot()!=snapshot:raise ValueError()
            if (verified.get('directory_metadata_verified',False) is not (directories is not None)
                    or verified.get('data_file_coverage_verified') is not require_data_coverage
                    or verified.get('required_content_verified',False) is not (required is not None)
                    or before['metadata_digest'] != after['metadata_digest']
                    or verified['archive_bytes'] != before['size_bytes']
                    or copied['archive_bytes'] != before['size_bytes']
                    or verified['archive_sha256'] != copied['archive_sha256']):
                raise ValueError()
            check()
            result = dict(result='backup_copy_read_verified', metadata_digest=after['metadata_digest'],
                observed_at=after['observed_at'], archive_sha256=verified['archive_sha256'],
                archive_bytes=verified['archive_bytes'], components=verified['components'],
                authenticated_encryption_verified=verified['authenticated_encryption_verified'],
                source_authenticated=False, recovery_verified=False, execution_authorized=False,
                temporary_copy_removed=True, plaintext_written=False,required_content_verified=required is not None,
                source_content_stable=source_manifest is not None or source_snapshot is not None,data_file_coverage_verified=require_data_coverage,
                directory_metadata_verified=directories is not None)
        return result
    except Exception:
        raise BackupAcquisitionError('Bound backup acquisition unavailable or inconsistent') from None


def acquire_approved_backup_review(token, backup_slug, bindings, *, source, directory,
                                   location, created_after, created_before, password, stop=None,require_data_coverage=True):
    """Pin approved parent/cycle/config evidence across the entire backup read.

    Source sessions span both fresh file collections. Matching file bytes alone
    must not hide a revoked/replaced maintenance hold between those collections.
    Complete regular-file coverage is mandatory on this approved path, on both
    source and archive sides. This retains non-authoritative recovery flags.
    """
    from cloud_approved_recovery import ApprovedRecoveryCollection
    try:
        if type(source) is not ApprovedRecoveryCollection or require_data_coverage is not True: raise ValueError()
        baseline=source.binding_record()
        with source.session(stop=stop,include_directories=True) as collect:
            result=acquire_backup_review(token, backup_slug, bindings, directory=directory,
                location=location, created_after=created_after, created_before=created_before,
                password=password, source_snapshot=collect, stop=stop,require_data_coverage=True)
            if (type(result) is not dict or any(result.get(key) is not True for key in
                    ('source_content_stable','required_content_verified','data_file_coverage_verified','directory_metadata_verified'))):raise ValueError()
            # ApprovedRecoveryCollection uses exact-type clients requiring the
            # independently bound inventory digest and source coverage evidence.
        if source.binding_record()!=baseline:raise ValueError()
        return dict(result,source_regular_file_coverage_verified=True,
                    approved_source_binding_digest=baseline['binding_digest'],
                    approved_maintenance_components=baseline['components'])
    except Exception:
        raise BackupAcquisitionError('Approved backup acquisition unavailable or changed') from None


def recheck_approved_backup_review(token, backup_slug, bindings, *, source, record,
                                   location, created_after, created_before,
                                   clock=None, monotonic=None):
    """Recheck backup metadata and the exact original approved held source."""
    from cloud_approved_recovery import ApprovedRecoveryCollection
    if type(source) is not ApprovedRecoveryCollection:
        raise BackupAcquisitionError('Approved backup continuity unavailable or changed')
    return _recheck_backup_review(token,backup_slug,bindings,source=source,record=record,
        location=location,created_after=created_after,created_before=created_before,
        clock=clock,monotonic=monotonic)


def recheck_backup_metadata(token, backup_slug, bindings, *, record,
                            location, created_after, created_before,
                            clock=None, monotonic=None):
    """Metadata-only continuity for a private verified copy after replacement.

    Does not contact original parents or prove current maintenance custody.
    The caller must separately bind current held observations to the backup.
    """
    return _recheck_backup_review(token,backup_slug,bindings,source=None,record=record,
        location=location,created_after=created_after,created_before=created_before,
        clock=clock,monotonic=monotonic)


def _recheck_backup_review(token, backup_slug, bindings, *, source, record,
                           location, created_after, created_before,
                           clock=None, monotonic=None):
    """Fresh metadata and optional original hold continuity; never authority.

    `record` must be retained privately from approved acquisition. A matching
    metadata record does not rehash stored archive bytes or certify recovery.
    No download, password, filesystem staging or execution permission is used.
    """
    import copy
    import math
    import time
    from cloud_approved_recovery import ApprovedRecoveryCollection
    try:
        wall=clock if clock is not None else time.time
        tick=monotonic if monotonic is not None else time.monotonic
        if (source is not None and type(source) is not ApprovedRecoveryCollection
                or not callable(wall) or not callable(tick)):raise ValueError()
        saved=copy.deepcopy(record);bound=copy.deepcopy(bindings)
        if (type(saved) is not dict or saved.get('result')!='backup_copy_read_verified'
                or any(saved.get(key) is not True for key in (
                    'authenticated_encryption_verified','temporary_copy_removed',
                    'required_content_verified','source_content_stable','data_file_coverage_verified',
                    'directory_metadata_verified','source_regular_file_coverage_verified'))
                or any(saved.get(key) is not False for key in (
                    'source_authenticated','recovery_verified','execution_authorized','plaintext_written'))
                or any(type(saved.get(key)) is not str or re.fullmatch(r'[a-f0-9]{64}',saved[key]) is None
                    for key in ('metadata_digest','archive_sha256','approved_source_binding_digest'))
                or type(saved.get('archive_bytes')) is not int or not 0<saved['archive_bytes']<=2**40):raise ValueError()
        start_wall,start_tick=wall(),tick()
        def valid(value):return type(value) in (int,float) and math.isfinite(value) and value>=0
        if not valid(start_wall) or not valid(start_tick):raise ValueError()
        last_wall,last_tick=start_wall,start_tick
        def check():
            nonlocal last_wall,last_tick
            now,elapsed=wall(),tick()
            if (not valid(now) or not valid(elapsed) or not last_wall<=now<=start_wall+30
                    or not last_tick<=elapsed<=start_tick+30):raise ValueError()
            last_wall,last_tick=now,elapsed
            return now
        expected=saved['approved_source_binding_digest']
        if source is not None and source.binding_digest()!=expected:raise ValueError()
        check()
        transport=SupervisorBackupReviewTransport(token,backup_slug)
        metadata=collect_backup_review(transport,backup_slug,bound,location=location,
            created_after=created_after,created_before=created_before,clock=check,monotonic=tick)
        check()
        if (metadata.get('protected') is not True or metadata.get('stable_across_reads') is not True
                or metadata.get('metadata_digest')!=saved['metadata_digest']
                or type(metadata.get('size_bytes')) is not int
                or metadata['size_bytes']!=saved['archive_bytes']):raise ValueError()
        if source is not None and source.binding_digest()!=expected:raise ValueError()
        observed_at=int(check())
        return dict(result='backup_metadata_match' if source is None else 'backup_metadata_and_hold_match',
            held_source_continuity_verified=source is not None,observed_at=observed_at,
            approved_source_binding_digest=expected,metadata_digest=saved['metadata_digest'],
            historical_archive_sha256=saved['archive_sha256'],
            archive_content_reverified=False,source_authenticated=False,
            recovery_verified=False,execution_authorized=False)
    except Exception:
        raise BackupAcquisitionError('Approved backup continuity unavailable or changed') from None
