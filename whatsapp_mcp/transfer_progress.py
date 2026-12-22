"""Transient, process-local transfer measurements for the admin queue view."""
from math import ceil
from threading import Lock
from time import monotonic


ACTIVE_SECONDS = 15 * 60
RESULT_SECONDS = 60
MAX_ACTIVE = 64
MAX_RESULTS = 12
RATE_WINDOW_SECONDS = 30
SAMPLE_SECONDS = 1
_PHASES = {'upload': ('receiving', 'dispatching'), 'download': ('preparing', 'reading')}
_RESULTS = ('complete', 'failed', 'unconfirmed')


def _samples(prior, row, now):
    """Keep one baseline per second and the latest measured byte count, per leg."""
    if row['stage'] in _RESULTS or row['stage'] == 'dispatching':
        return ()
    point = (now, row['current'])
    if not prior or prior[1]['stage'] != row['stage']:
        return (point,)
    points = prior[2]
    if row['current'] == prior[1]['current']:
        return points
    if now - points[-1][0] >= RATE_WINDOW_SECONDS:
        return (point,)
    # Preserve the first observation even during bursts of tiny pages.
    if len(points) > 1 and points[-1][0] - points[-2][0] < SAMPLE_SECONDS:
        points = points[:-1]
    while len(points) > 1 and now - points[1][0] >= RATE_WINDOW_SECONDS:
        points = points[1:]
    return points + (point,)


def _snapshot(record, now):
    _, row, points = record
    result = row.copy()
    if (len(points) < 2 or now - points[-1][0] >= RATE_WINDOW_SECONDS
            or row['current'] == row['total']):
        return result
    start, baseline = points[0]
    if points[-1][0] - start < SAMPLE_SECONDS:
        return result
    # Elapsed time includes pauses. Never count polling or retries as progress.
    rate = (row['current'] - baseline) / (now - start)
    result['bytes_per_second'] = rate
    if row['total'] is not None:
        result['remaining_seconds'] = ceil((row['total'] - row['current']) / rate)
    return result


class TransferProgress:
    """Track opaque per-transfer keys privately. Never use this as a delivery receipt."""

    def __init__(self, clock=monotonic):
        self._clock = clock
        self._lock = Lock()
        self._active = {}
        self._results = {}

    def _expire(self, now):
        for records in (self._active, self._results):
            # New observations move to the end, so only scan the expired prefix.
            while records:
                key = next(iter(records))
                if records[key][0] > now:
                    break
                del records[key]

    def update(self, account, direction, key, stage, current=None, total=None):
        """Observe cumulative bytes. Ignore malformed or late telemetry."""
        phases = _PHASES.get(direction)
        if (not phases or stage not in phases + _RESULTS
                or not isinstance(account, str) or not account
                or (current is not None and (type(current) is not int or current < 0))
                or (total is not None and (type(total) is not int or total <= 0))):
            return
        identity = (account, direction, key)
        with self._lock:
            now = self._clock()
            self._expire(now)
            prior = self._active.get(identity) or self._results.get(identity)
            if prior:
                previous = prior[1]
                old = previous['stage']
                if old in _RESULTS and not (old == 'unconfirmed' and stage in ('complete', 'failed')):
                    return
                if old == phases[1] and stage == phases[0]:
                    return
                # Download preparation and paged reads measure different legs.
                reset = old == 'preparing' and stage == 'reading' and current is not None
                if total is None:
                    total = previous['total']
                elif not reset and previous['total'] not in (None, total):
                    return
                if not reset:
                    current = max(previous['current'], current or 0)
            current = current or 0
            if total is not None and current > total:
                return
            row = dict(account=account, direction=direction, stage=stage, current=current, total=total)
            if prior and row == previous:
                return
            self._active.pop(identity, None)
            self._results.pop(identity, None)
            if stage in _RESULTS:
                records, ttl, limit = self._results, RESULT_SECONDS, MAX_RESULTS
            else:
                records, ttl, limit = self._active, ACTIVE_SECONDS, MAX_ACTIVE
            records[identity] = (now + ttl, row, _samples(prior, row, now))
            if len(records) > limit:
                del records[next(iter(records))]

    def rows(self, accounts=None):
        """Return independent snapshots, active first and newest results first."""
        with self._lock:
            now = self._clock()
            self._expire(now)
            snapshots = [(key, _snapshot(record, now)) for (_, _, key), record in
                         (*self._active.items(), *reversed(self._results.items()))]
        if not snapshots or accounts is None:
            return [row for _, row in snapshots]
        # Never relabel an old transfer with a newly linked account's name.
        from contextlib import closing
        with closing(accounts.connect()) as db:
            names = {(ref, gen): name for ref, gen, name in
                     db.execute('SELECT ref, request_key, name FROM accounts')}
        return [dict(row, account=names[row['account'], key[0]]) for key, row in snapshots
                if (row['account'], key[0]) in names]
