"""One sealed invocation. The caller supplies a verified ParallelSession and private pipes.

The controller owns all credentials. Never use a terminal with echo or line
editing enabled. There is no network, file exchange or transcript logging here.
"""
from concurrent.futures import Future, TimeoutError as FutureTimeout
import json
import os
from select import select
from threading import Event, Lock, Thread
from time import monotonic

from dot_voice_worker import MAX_PART, MAX_CHUNK
from voice_pipeline import Failure, Gap, require, remaining, MAX_LEASE_SECONDS, MAX_WINDOW_SECONDS

FRAME_LIMIT = 512 * 1024
WRITE_LIMIT = 10
LOCAL_WAIT = .05
MAX_PAGES = (MAX_PART + MAX_CHUNK - 1) // MAX_CHUNK


def _stage(error):
    if not isinstance(error, Failure):
        return 'transport'
    reason = str(error)
    if reason in ('authorization', 'receipt', 'lease_deadline', 'decode', 'recognition'):
        return reason
    if reason in ('metadata', 'sequence', 'duration', 'integrity', 'chunk', 'window'):
        return 'integrity'
    if reason in ('no_speech', 'model', 'result_size', 'recognition_stall'):
        return 'recognition'
    return 'cancelled' if reason == 'closed' else 'transport'


class _Link:
    def __init__(self, source, sink, session):
        self.source, self.sink, self.session = source, sink, session
        self.sequence = 0
        self.deadline = monotonic() + MAX_WINDOW_SECONDS
        self.lock = Lock()
        self.pending = {}
        self.stop = Event()
        self.reader = Thread(target=self._receive, daemon=True)

    def _write(self, data, *, deadline=None):
        frame = memoryview((json.dumps(data, ensure_ascii=True, allow_nan=False,
                                       separators=(',', ':')) + '\n').encode())
        require(len(frame) <= FRAME_LIMIT, 'result_size')
        end = monotonic() + WRITE_LIMIT
        if deadline is not None:
            end = min(end, deadline)
        while frame:
            require(select([], [self.sink], [], remaining(end))[1], 'transport')
            try:
                n = os.write(self.sink, frame)
            except BlockingIOError:
                continue
            require(n > 0, 'transport')
            frame = frame[n:]

    def request(self, op, **values):
        with self.lock:
            require(not self.stop.is_set(), 'closed')
            control = op != 'read'
            deadline = self.deadline
            if control:
                bound = self.session.control_deadline(values['part'], values['part_sha256'])
                deadline = min(deadline, bound)
            remaining(deadline)
            self.sequence += 1
            key = self.sequence
            future = self.pending[key] = Future()
            self._write(dict(op=op, id=key, **values), deadline=deadline)
        # The sole terminal writer may still be delivering a wide page.
        # Wait on this exact request, with no resubmission on timeout.
        if not control:
            return future.result(timeout=min(MAX_LEASE_SECONDS, remaining(deadline)))
        try:
            reply = future.result(timeout=remaining(deadline))
        except FutureTimeout:
            raise Failure('lease_deadline') from None
        remaining(deadline)
        require(not self.stop.is_set(), 'closed')
        return reply

    def _receive(self):
        buffer = bytearray()
        try:
            while not self.stop.is_set():
                if not select([self.source], [], [], .25)[0]:
                    continue
                data = os.read(self.source, 65536)
                require(data, 'transport')
                buffer.extend(data)
                while b'\n' in buffer:
                    pos = buffer.index(10)
                    require(pos < FRAME_LIMIT, 'transport')
                    obj = json.loads(buffer[:pos].decode('utf-8'))
                    del buffer[:pos+1]
                    require(type(obj) is dict and set(obj) == {'id','reply'}
                            and type(obj['id']) is int and type(obj['reply']) is dict, 'transport')
                    with self.lock:
                        task = self.pending.pop(obj['id'])
                    task.set_result(obj['reply'])
                require(len(buffer) < FRAME_LIMIT, 'transport')
        except Exception:
            if not self.stop.is_set():
                self.abort()
                self.session.close()

    def abort(self):
        self.stop.set()
        with self.lock:
            for task in self.pending.values():
                task.set_exception(Failure('transport'))
            self.pending.clear()

    def authorize(self, part, digest):
        answer = self.request('verify', part=part, part_sha256=digest)
        return (type(answer.get('part')) is int and
                answer == dict(state='authorized', part=part, part_sha256=digest))

    def fetch(self, part, future):
        pages, offset = [], 0
        try:
            for _ in range(MAX_PAGES):
                page = self.request('read', part=part, byte_offset=offset)
                require('error_code' not in page and not page.get('isError') and
                        page.get('part') == part and page.get('byte_offset') == offset and
                        page.get('window') == self.session.width, 'metadata')
                pages.append(page)
                if page.get('part_complete') is True:
                    future.set_result(pages)
                    return
                offset += MAX_CHUNK
                require(page.get('next_byte_offset') == offset, 'sequence')
            raise Failure('incomplete')
        except Exception as error:
            future.set_exception(error)

    def process(self):
        session = self.session
        fetching = None
        while not session.done:
            remaining(self.deadline)
            require(not self.stop.is_set(), 'transport')
            # poll may wait for final authorization. The independent reader
            # continues to service verification and the one outstanding fetch.
            if session.next_part > session.completed + session.gaps:
                result = session.poll(0 if fetching and fetching.done() else LOCAL_WAIT)
                if result is not None:
                    args = dict(part=result.part, part_sha256=result.part_sha256)
                    if isinstance(result, Gap):
                        stage = 'decode' if result.stage == 'decode_timeout' else 'recognition'
                        report = self.request('gap', **args, failure_stage=stage,
                                              start_ms=result.start_ms, end_ms=result.end_ms)
                    else:
                        report = self.request('result', **args, text=result.text)
                    session.confirm(report)
                    del result
                    continue
            if fetching is None and session.capacity:
                fetching = Future()
                Thread(target=self.fetch, args=(session.next_part, fetching), daemon=True).start()
            if fetching and (fetching.done() or session.next_part == session.completed + session.gaps):
                pages = fetching.result(timeout=remaining(self.deadline))
                fetching = None
                session.submit(pages, lease_expires=pages[-1]['lease_expires'],
                               authorize=lambda i=session.next_part, d=pages[-1]['part_sha256']:
                                   self.authorize(i, d))
                del pages
        return dict(op='done', completed=session.completed, gaps=session.gaps)


def run(session, input_fd=0, output_fd=1):
    """Called once by the private guarded launcher after checking its model and seal."""
    link = _Link(input_fd, output_fd, session)
    blocking = os.get_blocking(output_fd)
    try:
        os.set_blocking(output_fd, False)
        link.reader.start()
        try:
            final = link.process()
        except Exception as error:
            final = dict(op='failed', stage=_stage(error))
        finally:
            link.abort()
            session.close()
            link.reader.join(1)
        try:
            link._write(final)
        except (OSError, Failure):
            return False
        return final['op'] == 'done'
    finally:
        os.set_blocking(output_fd, blocking)
