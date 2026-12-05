"""Loopback HTTP connections bound to a native worker's Linux UID."""
from http.client import HTTPConnection
from pathlib import Path
import socket
import struct
import time

from accounts import SLOTS


def socket_address(address):
    host, port = address
    word = struct.unpack('=I', socket.inet_aton(host))[0]
    return f'{word:08X}:{port:04X}'


class WorkerConnection(HTTPConnection):
    def __init__(self, ref, timeout):
        index = SLOTS.index(ref)
        super().__init__('127.0.0.1', 18100 + index, timeout=timeout)
        self.uid = 63000 + index

    def connect(self):
        super().connect()
        try:
            # Inspect the server half of this exact established TCP connection
            # before HTTPConnection can transmit a credential. A stale listener
            # on the same port owned by another account must receive no headers.
            local = socket_address(self.sock.getpeername())
            remote = socket_address(self.sock.getsockname())
            deadline = time.monotonic() + .5
            while True:
                rows = Path('/proc/net/tcp').read_text().splitlines()[1:]
                for row in rows:
                    cols = row.split()
                    if cols[1:4] == [local, remote, '01'] and int(cols[7]) == self.uid:
                        return
                if time.monotonic() >= deadline:
                    raise ConnectionError('Account worker identity unavailable')
                time.sleep(.02)
        except BaseException:
            self.close()
            raise
