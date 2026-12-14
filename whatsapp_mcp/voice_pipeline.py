"""Portable per-invocation transcription lifecycle. No transport, engine or UI imports."""
from concurrent.futures import Future
from dataclasses import dataclass, field
from threading import Thread
from typing import Literal
from time import monotonic, sleep, time

MAX_LEASE_SECONDS = 300
MAX_WINDOW_SECONDS = 3600
REPORT_MARGIN = 15
RECOGNITION_IDLE_SECONDS = 180
RETRY_DELAYS = (0.25, 0.5)
LOCAL_TRANSIENT = frozenset(('decode_timeout', 'recognition_resource'))


class Failure(Exception):
    """Fixed local diagnostic category. Never include content."""


@dataclass(frozen=True)
class Part:
    index: int
    total: int
    start_ms: int
    end_ms: int
    digest: str


@dataclass(frozen=True)
class Attempt:
    text: str = field(repr=False)
    samples: int
    language: str | None = None


@dataclass(frozen=True)
class Result:
    part: int
    parts: int
    part_sha256: str
    samples: int
    text: str = field(repr=False)
    language: str | None = None


@dataclass(frozen=True)
class Gap:
    part: int
    parts: int
    part_sha256: str
    stage: str
    start_ms: int
    end_ms: int


@dataclass(frozen=True)
class Progress:
    completed: int
    gaps: int
    total: int

    @property
    def percent(self):
        return 100 * self.completed // self.total if self.total else 0


@dataclass(frozen=True)
class MeasuredProgress:
    stage: Literal['download', 'split', 'recognition']
    measured: int
    total: int
    gaps: int = 0

    def __post_init__(self):
        if not 0 <= self.gaps <= self.measured <= self.total or self.total <= 0:
            raise ValueError('Invalid measurement')

    @property
    def percent(self):
        return 100 * (self.measured - self.gaps) // self.total


def require(condition, stage):
    if not condition:
        raise Failure(stage)


def remaining(deadline):
    seconds = deadline - monotonic()
    require(seconds > 0, 'lease_deadline')
    return seconds


def authorized(authorize, deadline):
    remaining(deadline)
    require(authorize() is True, 'authorization')
    remaining(deadline)


def authorize_assembly(chunks, authorize, deadline):
    """Already released pages only need local integrity checks before process().

    Iteration of a lazy source can fetch more media, so authorize it before
    consuming anything. Never carry a grant across assembly. process() checks
    again before decode/inference, each retry and release of a result or gap.
    """
    remaining(deadline)
    if type(chunks) not in (list, tuple) or any(type(page) is not dict for page in chunks):
        authorized(authorize, deadline)


@dataclass(frozen=True)
class PartStatus:
    """Local measurements only. Completion requires a checked report receipt."""
    index: int
    state: Literal['processing', 'awaiting_report', 'completed', 'failed', 'cancelled']
    attempts: int = 0
    segments: int = 0


@dataclass
class RecognitionActivity:
    """Per-attempt signal tracker. Only advancing provider work resets idle time."""
    deadline: float
    last_signal: float = field(default_factory=monotonic)
    segments: int = 0

    def check(self, now):
        require(now < self.deadline, 'lease_deadline')
        require(now - self.last_signal < RECOGNITION_IDLE_SECONDS, 'recognition_stall')

    def advance(self, ordinal, now):
        self.check(now)
        require(type(ordinal) is int and ordinal == self.segments + 1 and
                now >= self.last_signal, 'incomplete_frame')
        self.segments = ordinal
        self.last_signal = now


class TranscriptionPipeline:
    """Ordered session. Only a fully verified local part can opt into bounded recovery."""
    def __init__(self):
        self.completed = self.samples = self.total = self.next_ms = 0
        self.gaps = []
        self.deadline = monotonic() + MAX_WINDOW_SECONDS
        self.closed = False

    @property
    def progress(self):
        return Progress(self.completed, len(self.gaps), self.total)

    def lease_deadline(self, expiry):
        now = time()
        require(type(expiry) in (int, float) and now < expiry <= now + MAX_LEASE_SECONDS + 1,
                'lease_deadline')
        deadline = min(self.deadline, monotonic() + expiry - now) - REPORT_MARGIN
        remaining(deadline)
        return deadline

    def process(self, part, attempt, *, authorize, deadline, local=False, allow_silence=False):
        require(not self.closed, 'closed')
        self.closed = True
        deadline = min(deadline, self.deadline)
        require(part.index == self.completed + len(self.gaps) and
                0 <= part.index < part.total <= 20 and self.total in (0, part.total) and
                part.start_ms == self.next_ms and part.start_ms < part.end_ms <= 2700000, 'sequence')
        self.total = part.total
        result = process_one(part, attempt, authorize=authorize, deadline=deadline,
                             local=local, allow_silence=allow_silence)
        if isinstance(result, Gap):
            self.gaps.append(result)
        else:
            self.samples += result.samples
            self.completed += 1
        self.next_ms = part.end_ms
        self.closed = part.index + 1 == part.total
        return result


def process_one(part, attempt, *, authorize, deadline, local=False, allow_silence=False):
    """Run one admitted part. The caller owns ordering and commits its result."""
    for index in range(len(RETRY_DELAYS)+1):
        authorized(authorize, deadline)
        try:
            value = attempt(deadline)
        except Failure as exc:
            reason = str(exc)
            if local and reason in LOCAL_TRANSIENT:
                if index < len(RETRY_DELAYS):
                    delay = RETRY_DELAYS[index]
                    require(remaining(deadline) > delay, 'lease_deadline')
                    sleep(delay)
                    continue
            elif not (allow_silence and reason == 'no_speech' and part.total > 1):
                raise
            authorized(authorize, deadline)
            result = Gap(part.index, part.total, part.digest, reason, part.start_ms, part.end_ms)
        else:
            require(isinstance(value, Attempt) and isinstance(value.text, str)
                    and value.text.strip() and value.samples > 0, 'no_speech')
            authorized(authorize, deadline)
            result = Result(part.index, part.total, part.digest, value.samples, value.text, value.language)
        return result


class Pending:
    """Keep one private result until the controller collects it. A short wait can yield."""
    def __init__(self, task, deadline):
        self._result = Future()
        self._deadline = deadline
        def run():
            try:
                self._result.set_result(task())
            except Failure as exc:
                self._result.set_exception(Failure(str(exc)))
            except Exception:
                self._result.set_exception(Failure('worker'))
        Thread(target=run).start()

    def poll(self, seconds=5):
        if not self._result.done():
            try:
                self._result.result(timeout=min(seconds, remaining(self._deadline)))
            except TimeoutError:
                remaining(self._deadline)
                return None
        remaining(self._deadline)
        return self._result.result()
