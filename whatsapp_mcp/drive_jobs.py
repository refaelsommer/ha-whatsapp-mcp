"""Drive transfer identifiers, upload bounds and progress increments."""
import re


JOB_PATTERN = r'media_[a-f0-9]{32}'
JOB_SCHEMA_PATTERN = f'^{JOB_PATTERN}$'
MAX_DOCUMENT_BYTES = 2_000_000_000
MAX_UPLOAD_BYTES = MAX_DOCUMENT_BYTES
PROGRESS_INCREMENT_PERCENT = 5
PROGRESS_BUCKETS = 100 // PROGRESS_INCREMENT_PERCENT


def valid_job(value):
    return isinstance(value, str) and re.fullmatch(JOB_PATTERN, value) is not None


def valid_receipt(value):
    return isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value) is not None
