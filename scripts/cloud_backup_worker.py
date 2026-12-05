"""Linux process limits for the private backup verifier (not a security sandbox).

Passwords travel over a bounded anonymous pipe, never argv/environment/files.
No live acquisition, restore, permission change or execution authority is added.
"""
import json
import math
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import time
import threading

MAX_WIRE = 16384
BACKUP_MAX_WIRE = 65536
ERROR = 'Bound backup worker failed or exceeded limits'


class BackupWorkerError(ValueError):
    pass


def _exchange(command, payload, wall_seconds, *, stop=None, max_wire=MAX_WIRE):
    """Bound pipe traffic and lifetime, including failed or stuck child workers."""
    process = None
    try:
        if stop is not None and (type(stop) is not threading.Event or stop.is_set()):raise ValueError()
        if type(max_wire) is not int or max_wire not in (MAX_WIRE, BACKUP_MAX_WIRE):raise ValueError()
        if len(payload) > max_wire:
            raise ValueError()
        deadline = time.monotonic() + wall_seconds
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, close_fds=True, start_new_session=True,
            env={'PYTHONDONTWRITEBYTECODE': '1', 'LANG': 'C.UTF-8'})
        output = bytearray()
        pending = memoryview(payload)
        with selectors.DefaultSelector() as selector:
            for stream, events in ((process.stdin, selectors.EVENT_WRITE),
                                   (process.stdout, selectors.EVENT_READ)):
                os.set_blocking(stream.fileno(), False)
                selector.register(stream, events)
            while selector.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0 or (stop is not None and stop.is_set()):
                    raise TimeoutError()
                for key, _ in selector.select(min(remaining,.05) if stop is not None else remaining):
                    if key.fileobj is process.stdin:
                        sent = os.write(key.fd, pending[:4096])
                        pending = pending[sent:]
                        if not pending:
                            selector.unregister(key.fileobj)
                            process.stdin.close()
                    else:
                        chunk = os.read(key.fd, 4096)
                        if not chunk:
                            selector.unregister(key.fileobj)
                            process.stdout.close()
                        else:
                            output.extend(chunk)
                            if len(output) > max_wire:
                                raise ValueError()
            remaining = deadline - time.monotonic()
            if stop is None:
                if remaining <= 0 or process.wait(timeout=remaining) != 0:raise ValueError()
            else:
                while True:
                    remaining=deadline-time.monotonic()
                    if stop.is_set() or remaining<=0:raise ValueError()
                    try:
                        if process.wait(timeout=min(remaining,.05))!=0:raise ValueError()
                        break
                    except subprocess.TimeoutExpired:pass
                if stop.is_set():raise ValueError()
        return bytes(output)
    except Exception:
        raise BackupWorkerError(ERROR) from None
    finally:
        if process is not None:
            # Also terminate any unexpected descendants still holding pipe FDs.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            for stream in (process.stdin, process.stdout):
                if stream is not None:
                    stream.close()
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                # An uninterruptible kernel task cannot be synchronously reaped.
                # Never wait indefinitely or report successful verification.
                pass


def verify_backup_in_worker(path, backup_slug, bindings, expected_sha256, *,
                            password=None, max_archive_bytes=2_000_000_000,
                            max_plaintext_bytes=4_000_000_000, max_members=100000,
                            wall_seconds=120, cpu_seconds=60, memory_bytes=512*1024*1024,required_files=None,stop=None,require_data_coverage=False,required_directories=None):
    """Return core verification evidence only after a bounded child exits cleanly.

    Linux only. RLIMIT_AS/CPU/CORE/FSIZE apply before archive/parser imports.
    RLIMIT_AS is virtual address space, not an RSS guarantee. This is not a
    filesystem/network sandbox. The caller still owns acquisition/provenance.
    """
    try:
        if (sys.platform != 'linux' or type(wall_seconds) not in (int, float)
                or not math.isfinite(wall_seconds) or not 0 < wall_seconds <= 300
                or type(cpu_seconds) is not int or not 1 <= cpu_seconds <= 300
                or type(memory_bytes) is not int or not 128*1024*1024 <= memory_bytes <= 1024**3):
            raise ValueError()
        from cloud_backup_archive import _required_files, _required_directories
        required=_required_files(required_files)
        directories=_required_directories(required_directories)
        if directories is not None and require_data_coverage is not True:raise ValueError()
        if type(require_data_coverage) is not bool or (require_data_coverage and required is None):raise ValueError()
        request = dict(path=str(path), backup_slug=backup_slug, bindings=bindings,
            expected_sha256=expected_sha256, password=password,
            max_archive_bytes=max_archive_bytes, max_plaintext_bytes=max_plaintext_bytes,
            max_members=max_members, timeout=wall_seconds,required_files=required,require_data_coverage=require_data_coverage,required_directories=directories)
        payload = json.dumps(dict(request=request, cpu_seconds=cpu_seconds,
            memory_bytes=memory_bytes), allow_nan=False, ensure_ascii=False, separators=(',', ':')).encode()
        raw = _exchange([sys.executable, '-E', '-s', '-B', str(Path(__file__).resolve()),
                         '--worker'], payload, wall_seconds,stop=stop,max_wire=BACKUP_MAX_WIRE)
        report = json.loads(raw)
        if (type(report) is not dict or report.get('result') != 'bound_archive_read_verified'
                or any(report.get(key) is not False for key in
                       ('source_authenticated', 'recovery_verified', 'execution_authorized', 'plaintext_written'))):
            raise ValueError()
        if report.get('required_content_verified') is not (required is not None):raise ValueError()
        if report.get('data_file_coverage_verified') is not require_data_coverage:raise ValueError()
        if report.get('directory_metadata_verified',False) is not (directories is not None):raise ValueError()
        if directories is not None:
            if type(report.get('components')) is not dict or set(report['components'])!=set(directories):raise ValueError()
            for role,items in directories.items():
                count=report['components'][role].get('required_directories_verified')
                if type(count) is not int or count!=len(items):raise ValueError()
        if required is not None:
            if type(report.get('components')) is not dict or set(report['components'])!=set(required):raise ValueError()
            for role,items in required.items():
                count=report['components'][role].get('required_files_verified')
                absent=sum(v.get('absent') is True for v in items.values())
                absence_count=report['components'][role].get('required_absences_verified')
                sqlite_count=report['components'][role].get('sqlite_files_verified')
                expected_sqlite=sum(v.get('sqlite') is True for v in items.values())
                device_count=report['components'][role].get('device_identities_verified')
                expected_devices=sum('device_jid' in v for v in items.values())
                if (type(count) is not int or count!=len(items)-absent
                        or type(absence_count) is not int or absence_count!=absent
                        or type(sqlite_count) is not int or sqlite_count!=expected_sqlite
                        or type(device_count) is not int or device_count!=expected_devices):raise ValueError()
        return report
    except Exception:
        raise BackupWorkerError(ERROR) from None


def _worker():
    try:
        import resource
        if sys.platform != 'linux':
            raise ValueError()
        # Bound initial IPC parsing before applying caller-selected limits.
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
        resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
        resource.setrlimit(resource.RLIMIT_CPU, (300, 300))
        payload = sys.stdin.buffer.read(BACKUP_MAX_WIRE + 1)
        if len(payload) > BACKUP_MAX_WIRE:
            raise ValueError()
        data = json.loads(payload)
        cpu, memory = data['cpu_seconds'], data['memory_bytes']
        if (type(cpu) is not int or not 1 <= cpu <= 300
                or type(memory) is not int or not 128*1024*1024 <= memory <= 1024**3):
            raise ValueError()
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
        from cloud_backup_archive import verify_backup_archive
        result = verify_backup_archive(**data['request'])
        output = json.dumps(result, allow_nan=False, separators=(',', ':')).encode()
        if len(output) > BACKUP_MAX_WIRE:
            raise ValueError()
        sys.stdout.buffer.write(output)
        sys.stdout.buffer.flush()
        return 0
    except BaseException:
        return 1


if __name__ == '__main__':
    sys.exit(_worker() if sys.argv[1:] == ['--worker'] else 1)
