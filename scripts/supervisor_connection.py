"""Connection lifetime for exact-route clients on the private Supervisor network."""
from contextlib import closing, contextmanager
import http.client
import socket
from threading import Event, Thread
import time


SUPERVISOR_HOST = '172.30.32.2'
SUPERVISOR_PORT = 80
CANCELLATION_POLL_SECONDS = 0.05


@contextmanager
def supervisor_response(method, path, headers, *, timeout, body=None, stop=None):
    deadline = time.monotonic() + timeout
    finished = Event()
    sock = None

    def check():
        if time.monotonic() >= deadline or (stop is not None and stop.is_set()):
            raise TimeoutError('Supervisor request interrupted')

    def interrupt_on_deadline():
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or (stop is not None and stop.is_set()):
                if sock is not None:
                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                return
            wait = remaining if stop is None else min(remaining, CANCELLATION_POLL_SECONDS)
            if finished.wait(wait):
                return

    check()
    conn = http.client.HTTPConnection(SUPERVISOR_HOST, SUPERVISOR_PORT, timeout=timeout)
    with closing(conn):
        watcher = Thread(target=interrupt_on_deadline, daemon=True)
        watcher.start()
        try:
            conn.connect()
            # HTTPConnection may detach this socket when the server sends Connection: close.
            sock = conn.sock
            check()
            conn.request(method, path, body=body, headers=headers)
            with conn.getresponse() as response:
                check()
                yield response, check
        finally:
            finished.set()
            watcher.join()
            if sock is not None:
                sock.close()
