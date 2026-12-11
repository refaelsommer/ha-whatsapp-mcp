"""Job references and upload bounds for the hosted Drive tools."""
import re


JOB_PATTERN = r'media_[a-f0-9]{32}'
JOB_SCHEMA_PATTERN = f'^{JOB_PATTERN}$'
MAX_UPLOAD_BYTES = 2_000_000_000


def valid_job(value):
    return isinstance(value, str) and re.fullmatch(JOB_PATTERN, value) is not None
