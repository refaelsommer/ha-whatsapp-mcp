"""Bounded exact-copy Supervisor download; no discovery, storage or restore.

Caller supplies approved credentials and a private binary sink, and owns partial
file cleanup. This internal HTTP route relies on HA's trusted app network; it is
not TLS server authentication. Returned hashes identify bytes, not provenance.
"""
import hashlib
import http.client
import math
import re
import socket
import threading
import time
from urllib.parse import urlencode


class BackupDownloadError(ValueError):
    pass


class SupervisorBackupDownloadTransport:
    def __init__(self, token, backup_slug, *, location, expected_size, timeout=120):
        valid_id = lambda value: type(value) is str and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value) is not None
        selected = '.local' if location is None else location
        if (type(token) is not str or re.fullmatch(r'[\x21-\x7e]{32,4096}', token) is None
                or not valid_id(backup_slug) or (selected != '.local' and not valid_id(selected))
                or type(expected_size) is not int or not 0 < expected_size <= 2_000_000_000
                or type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 < timeout <= 300):
            raise BackupDownloadError('Invalid backup download binding')
        self._token, self._size, self._timeout = token, expected_size, timeout
        self._route = '/backups/' + backup_slug + '/download?' + urlencode({'location': selected})

    def download_to(self, sink, *, stop=None):
        """Stream to a trusted binary sink; return no metadata from HTTP headers.

        Sink.write must consume and return the exact chunk length. No retries or
        resume occur. Errors may leave partial bytes; caller must clean them up.
        The timer interrupts network I/O, not blocked filesystem sink writes.
        """
        conn = None
        timer = None
        watcher = None
        finished = threading.Event()
        sockets = []
        expired = threading.Event()
        try:
            if (stop is not None and type(stop) is not threading.Event) or not callable(getattr(sink, 'write', None)):
                raise ValueError()
            deadline = time.monotonic() + self._timeout
            def check():
                if expired.is_set() or (stop is not None and stop.is_set()) or time.monotonic() >= deadline:
                    raise TimeoutError()
            def abort():
                expired.set()
                for sock in sockets:
                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
            check()
            conn = http.client.HTTPConnection('172.30.32.2', 80, timeout=self._timeout)
            if stop is not None:
                def watch():
                    while not finished.wait(.05):
                        if stop.is_set():
                            abort()
                            return
                watcher = threading.Thread(target=watch, daemon=True)
                watcher.start()
            timer = threading.Timer(self._timeout, abort)
            timer.daemon = True
            timer.start()
            conn.connect()
            sockets.append(conn.sock)
            check()
            conn.request('GET', self._route, headers={'Authorization': 'Bearer ' + self._token,
                'Accept': 'application/tar', 'Accept-Encoding': 'identity', 'Connection': 'close'})
            response = conn.getresponse()
            check()
            if response.status != 200:
                raise ValueError()
            headers = response.getheaders()
            def values(name):
                return [v for k, v in headers if k.lower() == name]
            lengths, transfers = values('content-length'), values('transfer-encoding')
            # FileResponse has a known length. Reject ambiguity, ranges and
            # unsolicited transfer/content transformations before writing bytes.
            if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdecimal()
                    or len(lengths[0]) > 16 or int(lengths[0]) != self._size
                    or transfers or values('content-range')
                    or values('content-encoding') not in ([], ['identity'])
                    or values('content-type') != ['application/tar']):
                raise ValueError()
            digest = hashlib.sha256()
            received = 0
            while received < self._size:
                check()
                chunk = response.read1(min(65536, self._size-received))
                check()
                if not chunk:
                    raise ValueError()
                count = sink.write(chunk)
                if type(count) is not int or count != len(chunk):
                    raise ValueError()
                check()
                received += len(chunk)
                digest.update(chunk)
            check()
            return dict(result='backup_copy_streamed', archive_bytes=received,
                archive_sha256=digest.hexdigest(), source_authenticated=False,
                archive_integrity_verified=False, recovery_verified=False, execution_authorized=False)
        except Exception:
            raise BackupDownloadError('Bound backup download unavailable or inconsistent') from None
        finally:
            finished.set()
            if watcher is not None:watcher.join()
            if timer is not None:
                timer.cancel()
            if conn is not None:
                conn.close()
            for sock in sockets:
                sock.close()
