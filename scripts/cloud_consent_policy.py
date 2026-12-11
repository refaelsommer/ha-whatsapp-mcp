"""Time windows and persisted approval checks shared by operator consent flows."""
import math


LAST_UTC_SECOND = 253_402_300_799
MAX_APPROVAL_SECONDS = 60 * 60
PREFLIGHT_WINDOW_SECONDS = 30
PARENT_REPLY_TIMEOUT_SECONDS = 5


def valid_clock(value):
    return type(value) in (int, float) and 0 <= value <= LAST_UTC_SECOND and math.isfinite(value)


def valid_window(starts, expires):
    return (type(starts) is int and type(expires) is int and 0 <= starts < expires <= LAST_UTC_SECOND
            and expires - starts <= MAX_APPROVAL_SECONDS)


def active_record(row, document, starts, now):
    return (row is not None and row['approval'] == document and row['revoked_at'] is None
            and row['revoked_by'] is None and valid_clock(row['recorded_at'])
            and starts <= row['recorded_at'] <= now)
