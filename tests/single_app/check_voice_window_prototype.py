"""Offline scheduling experiment only. No network, media, recognition or production imports.

One controller serializes events from simulated concurrent attempts. The idealized
clock ignores CPU contention and transport overhead. Its units are arbitrary ticks.
"""
from dataclasses import dataclass
from hashlib import sha256
import heapq
import unittest


WIDTHS = (1, 2, 3, 4, 6, 8, 9)
MAX_PART_BYTES = 500 * 1024
MAX_RESULT_BYTES = 64 * 1024  # prototype buffer budget, never truncate
DURATIONS = (12, 2, 7, 3, 9, 1, 5, 4, 8, 6) * 2


@dataclass(frozen=True)
class Ticket:
    fence: object  # opaque identity for one account, generation, source, event and lease
    part: int
    digest: bytes


class Rejected(Exception):
    pass


class Authority:
    """Synthetic source with independent grants. No operation extends the lease."""
    def __init__(self, sizes):
        self.fence = object()
        self.now = 0
        self.expires = 300
        self.sizes = sizes
        self.tickets = [Ticket(self.fence, i, sha256(self.payload(i)).digest())
                        for i in range(len(sizes))]
        self.allowed = set(self.tickets)
        self.checks = []
        self.reads = []
        self.reports = []

    def payload(self, i):
        return bytes([i]) * self.sizes[i]

    def verify(self, ticket, stage):
        self.checks.append((ticket.part, stage))
        return self.now < self.expires and ticket.fence is self.fence and ticket in self.allowed

    def read(self, ticket):
        self.reads.append(ticket.part)
        return self.payload(ticket.part)

    def report(self, ticket, outcome):
        self.reports.append((ticket, outcome))
        return ticket, outcome


class Window:
    def __init__(self, source, width):
        if width not in WIDTHS or not 1 <= len(source.tickets) <= 20:
            raise ValueError('window')
        self.source, self.width = source, width
        self.tickets = tuple(source.tickets)
        self.released = self.committed = self.recognized = 0
        self.pending = {}  # running or waiting for earlier parts to commit
        self.peak_bytes = self.peak_slots = 0
        self.stopped = False

    def require(self, condition, reason):
        if self.stopped or not condition:
            self.pending.clear()
            self.stopped = True
            raise Rejected(reason)

    def call(self, operation, *args):
        self.require(not self.stopped, 'stopped')
        try:
            return operation(*args)
        except Exception:
            self.pending.clear()
            self.stopped = True
            raise Rejected('uncertain') from None

    def check(self, ticket, stage):
        self.require(self.call(self.source.verify, ticket, stage) is True, stage)

    def measure(self):
        self.peak_slots = max(self.peak_slots, len(self.pending))
        self.peak_bytes = max(self.peak_bytes, sum(len(data) for _, data in self.pending.values()))

    def release(self):
        """One explicit authorization per actual read and another before work."""
        self.require(not self.stopped, 'stopped')
        if self.released == len(self.tickets) or self.released - self.committed == self.width:
            return None
        ticket = self.tickets[self.released]
        self.check(ticket, 'release')
        self.require(self.source.sizes[ticket.part] <= MAX_PART_BYTES, 'size')
        data = self.call(self.source.read, ticket)
        self.require(0 < len(data) <= MAX_PART_BYTES and sha256(data).digest() == ticket.digest,
                     'integrity')
        self.check(ticket, 'attempt')
        self.pending[ticket] = ('running', data)
        self.released += 1
        self.measure()
        return ticket

    def finish(self, ticket, result=b'fixture', gap=False):
        self.require(ticket in self.pending and self.pending[ticket][0] == 'running', 'identity')
        self.check(ticket, 'result')
        self.require(type(result) is bytes and (not result if gap else 0 < len(result) <= MAX_RESULT_BYTES),
                     'result_size')
        self.pending[ticket] = ('gap' if gap else 'recognized', result)
        self.measure()
        while self.committed < self.released:
            head = self.tickets[self.committed]
            outcome, _ = self.pending[head]
            if outcome == 'running':
                break
            self.check(head, 'commit')
            receipt = self.call(self.source.report, head, outcome)
            self.require(receipt == (head, outcome), 'receipt')
            self.recognized += outcome == 'recognized'
            self.committed += 1
            del self.pending[head]


def simulate(width, durations=DURATIONS):
    """Outstanding work counts against capacity until the matching ordered receipt."""
    source = Authority([1024] * len(durations))
    window = Window(source, width)
    events = []
    while window.committed < len(durations):
        while (ticket := window.release()) is not None:
            heapq.heappush(events, (source.now + durations[ticket.part], ticket.part, ticket))
        source.now, _, ticket = heapq.heappop(events)
        window.finish(ticket)
    return source, window


class WindowTests(unittest.TestCase):
    def test_widths_ordered_receipts_and_independent_checks(self):
        for width in WIDTHS:
            with self.subTest(width=width):
                source, window = simulate(width)
                self.assertEqual(source.reads, list(range(20)))
                self.assertEqual(source.reports, [(t, 'recognized') for t in source.tickets])
                self.assertEqual((window.peak_slots, window.recognized, window.pending), (width, 20, {}))
                self.assertLessEqual(window.peak_bytes, width * 1024)
                for i in range(20):
                    self.assertEqual([stage for part, stage in source.checks if part == i],
                                     ['release', 'attempt', 'result', 'commit'])
                self.assertEqual(source.expires, 300)
                self.assertEqual(source.now, {1: 114, 2: 82, 3: 54, 4: 50, 6: 32, 8: 32, 9: 30}[width])
                if width == 1:
                    self.assertEqual(source.now, sum(DURATIONS))

    def test_slow_head_bounds_buffer_and_blocks_release(self):
        for width in WIDTHS:
            source = Authority([MAX_PART_BYTES] * 20)
            window = Window(source, width)
            head, *tail = [window.release() for _ in range(width)]
            for ticket in reversed(tail):
                window.finish(ticket, b'x' * MAX_RESULT_BYTES)
            self.assertIsNone(window.release())
            self.assertEqual((source.reports, source.reads), ([], list(range(width))))
            self.assertEqual(window.peak_bytes, width * MAX_PART_BYTES)
            window.finish(head, b'', gap=True)
            self.assertEqual((window.committed, window.recognized), (width, width - 1))
            self.assertEqual(source.reports[0], (head, 'gap'))
            self.assertEqual(window.release().part, width)

    def test_no_implicit_permission_for_next_part(self):
        source = Authority([1, 1])
        source.allowed.remove(source.tickets[1])
        window = Window(source, 2)
        first = window.release()
        with self.assertRaisesRegex(Rejected, 'release'):
            window.release()
        with self.assertRaises(Rejected):
            window.finish(first)
        self.assertEqual((source.reads, source.reports, window.pending), ([0], [], {}))

    def test_revoked_buffered_part_cannot_commit(self):
        source = Authority([1, 1, 1])
        window = Window(source, 3)
        a, b, c = [window.release() for _ in range(3)]
        window.finish(c)
        window.finish(b)
        source.allowed.remove(b)
        with self.assertRaisesRegex(Rejected, 'commit'):
            window.finish(a)
        self.assertEqual(source.reports, [(a, 'recognized')])
        self.assertFalse(window.pending)

    def test_expiry_or_changed_fence_discards_all_slots(self):
        for cause in ('expiry', 'generation'):
            source = Authority([1, 1])
            window = Window(source, 2)
            head = window.release()
            window.finish(window.release())
            if cause == 'expiry':
                source.now = source.expires
            else:
                source.fence = object()
            with self.assertRaisesRegex(Rejected, 'result'):
                window.finish(head)
            self.assertEqual((source.reports, window.pending), ([], {}))

    def test_tampered_bytes_fail_before_attempt(self):
        source = Authority([1])
        source.read = lambda ticket: b'x'
        with self.assertRaisesRegex(Rejected, 'integrity'):
            Window(source, 1).release()
        self.assertEqual(source.checks, [(0, 'release')])

    def test_wrong_digest_duplicate_and_oversize(self):
        for cause in ('digest', 'duplicate', 'oversize'):
            source = Authority([1, 1])
            window = Window(source, 2)
            head, tail = window.release(), window.release()
            if cause == 'duplicate':
                window.finish(tail)
            if cause == 'digest':
                tail = Ticket(tail.fence, tail.part, head.digest)
            with self.assertRaises(Rejected):
                window.finish(tail, b'x' * (MAX_RESULT_BYTES + 1) if cause == 'oversize' else b'x')
            self.assertEqual((source.reports, window.pending), ([], {}))

    def test_lost_or_mismatched_receipt_never_replayed(self):
        for reply in (None, 'wrong', 'timeout'):
            source = Authority([1, 1])
            window = Window(source, 2)
            a, b = window.release(), window.release()
            window.finish(b)
            def report(ticket, outcome):
                source.reports.append((ticket, outcome))
                if reply == 'timeout':
                    raise TimeoutError
                return (b, outcome) if reply else None
            source.report = report
            with self.assertRaisesRegex(Rejected, 'uncertain' if reply == 'timeout' else 'receipt'):
                window.finish(a)
            with self.assertRaises(Rejected):
                window.release()
            self.assertEqual((window.committed, window.pending, source.reports), (0, {}, [(a, 'recognized')]))


if __name__ == '__main__':
    unittest.main()
