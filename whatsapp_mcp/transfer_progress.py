"""Transient, process-local transfer measurements for the admin queue view."""
from math import ceil
from threading import Event, Lock
from contextlib import closing
import secrets
from time import monotonic


ACTIVE_SECONDS = 15 * 60
RESULT_SECONDS = 60
MAX_ACTIVE = 64
MAX_RESULTS = 12
RATE_WINDOW_SECONDS = 30
SAMPLE_SECONDS = 1
_PHASES = {'upload': ('receiving', 'dispatching'), 'download': ('preparing', 'reading')}
_RESULTS = ('cancelled', 'complete', 'failed', 'unconfirmed')


CANCEL_WAIT_SECONDS = 10
CANCEL_SECONDS = 30 * 60
MAX_CANCELLED = 256


def cancellation_result(*, by_bot=False, **metadata):
    from chat_payloads import result
    actor = 'The bot' if by_bot else 'The dashboard user'
    return result(dict(metadata, state='cancelled', reason_code='cancelled_by_bot' if by_bot else 'cancelled_by_user',
                       automatic_retry=False, reason=actor+' cancelled this transfer. Stop without retrying or sending the file.'))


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
        self._controls = {}
        self._cancelling = {}
        self._cancelled = {}

    def _expire(self, now):
        for records in (self._active, self._results):
            # New observations move to the end, so only scan the expired prefix.
            while records:
                key = next(iter(records))
                if records[key][0] > now:
                    break
                del records[key]
                self._controls.pop(key, None)
        while self._cancelled:
            key = next(iter(self._cancelled))
            if self._cancelled[key][0] > now:
                break
            del self._cancelled[key]

    def _remember(self, identity, by_bot):
        if identity not in self._cancelled:
            self._cancelled[identity] = (self._clock() + CANCEL_SECONDS, by_bot)
        if len(self._cancelled) > MAX_CANCELLED:
            del self._cancelled[next(iter(self._cancelled))]

    def bot_cancelled_upload(self, account, key):
        with self._lock:
            self._expire(self._clock())
            self._remember((account, 'upload', key), True)
        self.update(account, 'upload', key, 'cancelled')

    def cancellation(self, account, direction, key):
        identity = (account, direction, key)
        with self._lock:
            pending = self._cancelling.get(identity)
        # A coordinator denial can arrive before its concurrent cancel receipt.
        if pending:
            pending.wait(CANCEL_WAIT_SECONDS)
        with self._lock:
            entry = self._cancelled.get(identity)
            if entry and entry[0] > self._clock():
                return cancellation_result(by_bot=entry[1])
            return None

    def cancel(self, accounts, token):
        """Resolve a private per-row handle. Never hold the registry lock during worker I/O."""
        with self._lock:
            self._expire(self._clock())
            identity = next((k for k, entry in self._controls.items() if entry[0] == token), None)
            if identity is None or identity in self._cancelling or identity in self._cancelled:
                return False
            callback = self._controls[identity][1]
            done = self._cancelling[identity] = Event()
        confirmed = False
        try:
            from accounts import account_is_current
            account, _, key = identity
            with closing(accounts.connect()) as db:
                if not account_is_current(db, account, key[0]):
                    return False
            with self._lock:
                self._expire(self._clock())
                if self._controls.get(identity, (None,))[0] != token:
                    return False
            confirmed = callback() is True
            return confirmed
        finally:
            with self._lock:
                if confirmed:
                    self._remember(identity, False)
                self._cancelling.pop(identity, None)
                done.set()
            if confirmed:
                self.update(*identity, 'cancelled')

    def update(self, account, direction, key, stage, current=None, total=None, *, cancel=None):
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
            if identity in self._cancelled and stage != 'cancelled':
                return
            prior = self._active.get(identity) or self._results.get(identity)
            if prior:
                previous = prior[1]
                old = previous['stage']
                if old in _RESULTS and stage != 'cancelled' and not (old == 'unconfirmed' and stage in ('complete', 'failed')):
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
            if stage in _RESULTS or stage == 'dispatching':
                self._controls.pop(identity, None)
            elif cancel is not None and identity not in self._controls:
                self._controls[identity] = (secrets.token_hex(16), cancel)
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
                oldest = next(iter(records))
                del records[oldest]
                self._controls.pop(oldest, None)

    def rows(self, accounts=None):
        """Return independent snapshots, active first and newest results first."""
        with self._lock:
            now = self._clock()
            self._expire(now)
            snapshots = []
            for identity, record in (*self._active.items(), *reversed(self._results.items())):
                row = _snapshot(record, now)
                if accounts is not None and identity in self._controls and identity not in self._cancelling:
                    row['cancel_id'] = self._controls[identity][0]
                snapshots.append((identity[2], row))
        if not snapshots or accounts is None:
            return [row for _, row in snapshots]
        # Never relabel an old transfer with a newly linked account's name.
        with closing(accounts.connect()) as db:
            names = {(ref, gen): name for ref, gen, name in
                     db.execute('SELECT ref, request_key, name FROM accounts')}
        return [dict(row, account=names[row['account'], key[0]]) for key, row in snapshots
                if (row['account'], key[0]) in names]
