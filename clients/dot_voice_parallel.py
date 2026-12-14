"""Private staged Dot worker. One ordered controller per accepted invocation.

No network, credentials, media retrieval, reporting or progress writes here.
Use only in the pinned egress-denied host with an authenticated window grant.
"""
from concurrent.futures import Future
from contextlib import ExitStack
from dataclasses import dataclass
import multiprocessing
from threading import Condition, Lock, Thread
from time import monotonic
from typing import Callable

import dot_voice_worker as worker
from voice_pipeline import (Attempt, Failure, Gap, Part, PartStatus, Progress, RecognitionActivity, Result,
                            TranscriptionPipeline, authorized, process_one, remaining, require)


MAX_RESULT_BYTES = 64 * 1024
WATCH_SECONDS = 0.25


def _host(endpoints, folder, hashes, language):
    """Single pinned model with independent in-process lanes and one-way pipes."""
    try:
        # Use the established serial CPU budget for one verified part.
        # Parallel lanes keep one thread each, including a two-part note.
        lanes = len(endpoints)
        model = worker._load_model(folder, hashes, num_workers=lanes,
                                   cpu_threads=2 if lanes == 1 else 1)
    except Exception:
        # Never include a private path or loader exception in subprocess output.
        return
    threads = []
    for reader, writer in endpoints:
        thread = Thread(target=worker._child,
                        args=(reader, writer, folder, hashes, language, False),
                        kwargs={'model': model})
        thread.start()
        threads.append(thread)
    for thread in threads:
        thread.join()


@dataclass(repr=False)
class _Slot:
    part: Part
    deadline: float
    authorize: Callable[[], bool]
    activity: RecognitionActivity | None = None
    awaiting_release: bool = False
    release_requested: bool = False
    result: Result | Gap | None = None


class ParallelSession:
    """Serialize submit/poll/confirm on one controller. close() can interrupt.

    submit takes one complete list of already released pages, in part order.
    Bind each zero-argument authorize callback to that part, digest and original
    fence. It must return exactly True on fresh success and bound its own waits.
    The bridge must service these serialized callbacks even while polling.

    Poll returns only the next ordered result once. Report immediately and
    confirm the authenticated response before any more reads. On uncertainty
    exit the context. Never report twice or reuse another invocation's session.
    """
    def __init__(self, model_dir, verified_hashes, language=None, *, width=6):
        require(type(width) is int and 2 <= width <= worker.MAX_WINDOW_PARTS, 'window')
        require(language in (None, 'he', 'en'), 'language')
        self.width = width
        self._config = model_dir, dict(verified_hashes), language
        self._clock = TranscriptionPipeline()
        self._condition = Condition()
        self._checks = Lock()
        self._decoders = worker._Decoders()
        self._slots = {}
        self._status = {}
        self._pipes = []
        self._child = None
        self._failure = None
        self._issued = False
        self._idle = self._clock.deadline
        self._end_ms = self._samples = 0
        self.total = self.next_part = self.completed = self.gaps = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    @property
    def done(self):
        return self.total > 0 and self.completed + self.gaps == self.total

    @property
    def capacity(self):
        with self._condition:
            self._check()
            if self._issued:
                return 0
            return min(self.width - len(self._slots), (self.total or 20) - self.next_part)

    @property
    def part_status(self):
        """Ordered immutable snapshot. No identifiers, private text or audio."""
        with self._condition:
            return tuple(self._status.values())

    def _state(self, index, state):
        prior = self._status[index]
        self._status[index] = PartStatus(index, state, prior.attempts, prior.segments)

    def _start(self, total):
        ctx = multiprocessing.get_context('spawn')
        with ExitStack() as peers:
            endpoints = []
            # The authenticated window remains unchanged on the wire. A
            # verified shorter recording can never use its surplus lanes.
            for _ in range(min(self.width, total)):
                incoming, send = ctx.Pipe(duplex=False)
                peers.enter_context(incoming)
                self._pipes.append(send)
                receive, outgoing = ctx.Pipe(duplex=False)
                peers.enter_context(outgoing)
                self._pipes.append(receive)
                endpoints.append((incoming, outgoing))
            self._child = ctx.Process(target=_host, args=(endpoints, *self._config), daemon=True)
            self._child.start()
        Thread(target=self._watch, daemon=True).start()

    def _deadline(self):
        return min((slot.deadline for slot in self._slots.values()), default=self._idle)

    def control_deadline(self, part, digest):
        """Bound one exact callback by every unconfirmed slot's original expiry.

        The slot deadline already includes the reporting reserve. Never refresh
        a pending callback from a later read, renewal or acknowledgement.
        """
        with self._condition:
            self._check()
            slot = self._slots.get(part) if type(part) is int else None
            require(slot is not None and slot.part.digest == digest, 'authorization')
            return self._deadline()

    def _check(self):
        if self._failure:
            raise Failure(self._failure)
        if not self.done:
            if monotonic() >= self._deadline():
                self._shutdown('lease_deadline')
                raise Failure('lease_deadline')
            now = monotonic()
            for slot in self._slots.values():
                if slot.activity is not None:
                    try:
                        slot.activity.check(now)
                    except Failure as exc:
                        self._state(slot.part.index, "failed")
                        self._shutdown(str(exc))
                        raise
            if self._child and not self._child.is_alive():
                self._shutdown('incomplete_frame')
                raise Failure('incomplete_frame')

    def _watch(self):
        # A missing controller poll must never strand a child or buffered results.
        with self._condition:
            while not self._failure and not self.done:
                try:
                    self._check()
                except Failure:
                    return
                self._condition.wait(min(WATCH_SECONDS, self._deadline() - monotonic()))

    def _shutdown(self, reason):
        with self._condition:
            self._failure = self._failure or reason
            for index in self._slots:
                if self._status[index].state != 'failed':
                    self._state(index, 'cancelled')
            self._slots.clear()
            self._condition.notify_all()
            self._decoders.close()
            child, self._child = self._child, None
            if child and child.pid and reason and child.is_alive():
                child.terminate()
            for pipe in self._pipes:
                pipe.close()
            self._pipes.clear()
            if child and child.pid:
                child.join(1)
                if child.is_alive():
                    child.kill()
                    child.join(1)
                if not child.is_alive():
                    child.close()

    def close(self):
        self._shutdown(None if self.done else 'closed')

    def submit(self, pages, *, lease_expires, authorize):
        with self._condition:
            self._check()
            require(self.capacity > 0, 'window_full')
            try:
                deadline = self._clock.lease_deadline(lease_expires)
                require(callable(authorize), 'authorization')
                require(type(pages) in (list, tuple) and all(type(p) is dict for p in pages), 'metadata')
                require(all(type(p.get('window')) is int and p['window'] == self.width for p in pages), 'window')
                data, part = worker._assemble(pages, self.next_part, self.total)
                require(part.start_ms == self._end_ms and
                        part.start_ms < part.end_ms <= worker.MAX_SECONDS * 1000, 'sequence')
                if self._child is None:
                    self._start(part.total)
                slot = _Slot(part, deadline, authorize)
                self._slots[part.index] = slot
                self._status[part.index] = PartStatus(part.index, 'processing')
                self.next_part += 1
                self.total, self._end_ms = part.total, part.end_ms
                self._idle = deadline
                index = 2 * (part.index % self.width)
                pipes = self._pipes[index:index+2]
                Thread(target=self._run, args=(slot, data, pipes), daemon=True).start()
                self._condition.notify_all()
            except Failure as exc:
                self._shutdown(str(exc))
                raise
            except Exception:
                self._shutdown('transfer')
                raise Failure('transfer') from None

    def _authorize(self, slot):
        with self._checks:
            with self._condition:
                self._check()
            try:
                permitted = slot.authorize() is True
            except Exception:
                permitted = False
            with self._condition:
                self._check()
                if not permitted:
                    self._shutdown('authorization')
                return permitted

    def _run(self, slot, data, pipes):
        part = slot.part
        pcm = None
        sequence = 0
        recognized = False

        def release_check():
            # Hold the successful final pipeline authorization until the
            # controller is waiting for exactly this result. No earlier grant
            # can release buffered text, even if later parts finish first.
            with self._condition:
                self._check()
                self._state(part.index, 'awaiting_report')
                slot.awaiting_release = True
                self._condition.notify_all()
                while not slot.release_requested:
                    self._check()
                    self._condition.wait(remaining(slot.deadline))
            return self._authorize(slot)

        def check():
            return release_check() if recognized else self._authorize(slot)

        def attempt(deadline):
            nonlocal pcm, sequence, recognized
            sequence += 1
            with self._condition:
                self._check()
                self._status[part.index] = PartStatus(part.index, 'processing', sequence)
            if pcm is None:
                pcm = worker._decode(data, deadline, self._decoders)
                count = len(pcm) // 2
                require(abs(count * 1000 / worker.RATE - (part.end_ms - part.start_ms)) <= 1, 'duration')
                with self._condition:
                    self._check()
                    self._samples += count
                    require(self._samples <= worker.RATE * worker.MAX_SECONDS, 'duration')
            ticket = (part.index, sequence)
            frame = Future()
            remaining(deadline)
            with self._condition:
                self._check()
                activity = slot.activity = RecognitionActivity(deadline)

            def signal(ordinal):
                with self._condition:
                    self._check()
                    require(slot.activity is activity, 'incomplete_frame')
                    activity.advance(ordinal, monotonic())
                    self._status[part.index] = PartStatus(part.index, 'processing', sequence, ordinal)

            try:
                worker._exchange(*pipes, (ticket, deadline, pcm), frame, signal=signal)
                reply, error, text, _ = frame.result()
                with self._condition:
                    self._check()
            finally:
                with self._condition:
                    slot.activity = None
            remaining(deadline)
            require(reply == ticket, 'incomplete_frame')
            if error:
                raise Failure(error)
            require(isinstance(text, str) and len(text.encode('utf-8')) <= MAX_RESULT_BYTES, 'result_size')
            value = Attempt(text, len(pcm)//2)
            recognized = True
            pcm = None
            return value

        try:
            result = process_one(part, attempt, authorize=check,
                                 deadline=slot.deadline, local=True, allow_silence=True)
            if isinstance(result, Gap):
                # A gap has no private text. Recheck at its ordered report too.
                authorized(release_check, slot.deadline)
            with self._condition:
                self._check()
                slot.result = result
                self._condition.notify_all()
        except Failure as exc:
            self._shutdown(str(exc))
        except Exception:
            self._shutdown('worker')

    def poll(self, seconds=5):
        """Yield on a short wait. A ready result still needs a fresh live check."""
        with self._condition:
            self._check()
            require(not self._issued, 'receipt_pending')
            require(bool(self._slots), 'no_pending')
            slot = self._slots[self.completed + self.gaps]
            end = monotonic() + max(0, seconds)
            while not slot.awaiting_release:
                wait = min(end, self._deadline()) - monotonic()
                if wait <= 0:
                    self._check()
                    return None
                self._condition.wait(wait)
                self._check()
            slot.release_requested = True
            self._condition.notify_all()
            while slot.result is None:
                self._condition.wait(max(0, self._deadline() - monotonic()))
                self._check()
            self._issued = True
            return slot.result

    def confirm(self, report):
        """Only a successful ordered report frees capacity. Caller verifies origin."""
        with self._condition:
            self._check()
            require(self._issued, 'no_result')
            index = self.completed + self.gaps
            slot = self._slots[index]
            gap = isinstance(slot.result, Gap)
            progress = Progress(self.completed + int(not gap), self.gaps + int(gap), self.total)
            expected = dict(state='reported', stage='recognition', part=index,
                            part_sha256=slot.part.digest, completed=progress.completed,
                            gaps=progress.gaps, progress_percent=progress.percent)
            if gap:
                expected['failure_stage'] = 'decode' if slot.result.stage == 'decode_timeout' else 'recognition'
            if (type(report) is not dict or 'error_code' in report or report.get('isError')
                    or ('failure_stage' in report) != gap
                    or any(type(report.get(k)) is not type(v) or report[k] != v for k, v in expected.items())):
                self._shutdown('receipt')
                raise Failure('receipt')
            self._state(index, 'failed' if gap else 'completed')
            del self._slots[index]
            self.completed, self.gaps = progress.completed, progress.gaps
            self._issued = False
            if self.done:
                self._shutdown(None)
            self._condition.notify_all()
