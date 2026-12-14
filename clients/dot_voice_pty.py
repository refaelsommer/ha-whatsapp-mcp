"""Serialized non-echo transport for one sealed invocation. No unsolicited output."""
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from select import select
import termios
from threading import Thread
from time import monotonic

from dot_voice_bridge import run
from voice_pipeline import require, remaining, MAX_WINDOW_SECONDS

FRAGMENT = 15000
INPUT_FRAGMENT = 32000
WIRE = 32768
IDLE = 30
TURN = .03


def _send(fd, data, deadline):
    view = memoryview(data)
    while view:
        require(select([], [fd], [], remaining(deadline))[1], 'transport')
        try:
            count = os.write(fd, view)
        except BlockingIOError:
            continue
        require(count, 'transport')
        view = view[count:]


def _pump(source, sink, worker_in, worker_out):
    stop = monotonic() + MAX_WINDOW_SECONDS
    idle = monotonic() + IDLE
    buffer = bytearray()
    sequence = 1
    while True:
        if b'\n' not in buffer:
            require(len(buffer) < WIRE, 'transport')
            require(select([source], [], [], remaining(min(stop, idle)))[0], 'transport')
            batch = os.read(source, WIRE)
            require(batch, 'transport')
            buffer.extend(batch)
            continue
        pos = buffer.index(10)
        require(pos < WIRE, 'transport')
        raw = bytes(buffer[:pos])
        del buffer[:pos+1]
        if raw == b'!':
            return
        if raw == b'?':
            continue
        frame = json.loads(raw.decode('ascii'))
        require(type(frame) is dict and set(frame) == {'seq','data','sha256'}
                and type(frame['seq']) is int and frame['seq'] == sequence
                and type(frame['data']) is str, 'transport')
        data = frame['data'].encode('ascii')
        require(len(data) <= INPUT_FRAGMENT and sha256(data).hexdigest() == frame['sha256'], 'integrity')
        idle = monotonic() + IDLE
        if data:
            _send(worker_in, data, min(stop, idle))
        output = b''
        if select([worker_out], [], [], TURN)[0]:
            output = os.read(worker_out, FRAGMENT)
        result = dict(seq=sequence, data=output.decode('ascii'), sha256=sha256(output).hexdigest())
        response = json.dumps(result, separators=(',', ':')).encode('ascii') + b'\n'
        require(len(response) <= WIRE, 'transport')
        _send(sink, response, min(stop, idle))
        sequence += 1


def serve(session, source=0, sink=1):
    """Caller verifies identity and sets raw mode. Hashes only detect corruption."""
    def worker():
        try:
            run(session, read_fd, write_fd)
        finally:
            os.close(read_fd)
            os.close(write_fd)

    thread = None
    try:
        if os.isatty(source):
            flags = termios.tcgetattr(source)
            require(not flags[3] & (termios.ECHO | termios.ICANON)
                    and not flags[1] & termios.OPOST, 'transport')
        with ExitStack() as stack:
            read_fd, worker_in = os.pipe()
            stack.callback(os.close, worker_in)
            worker_out, write_fd = os.pipe()
            stack.callback(os.close, worker_out)
            thread = Thread(target=worker, daemon=True)
            thread.start()
            blocking = os.get_blocking(sink)
            try:
                os.set_blocking(sink, False)
                os.set_blocking(worker_in, False)
                _pump(source, sink, worker_in, worker_out)
            finally:
                os.set_blocking(sink, blocking)
    except Exception:
        return False
    finally:
        session.close()
        if thread and thread.is_alive():
            thread.join(3)
    return not thread.is_alive()
