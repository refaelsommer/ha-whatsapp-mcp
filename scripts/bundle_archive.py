"""Reproducible ZIP output for offline Home Assistant package builders."""
from io import BytesIO
import os
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ENTRY_TIMESTAMP = (2026, 1, 1, 0, 0, 0)
REGULAR_FILE_MODE = 0o100644


def archive_bytes(files):
    output = BytesIO()
    with ZipFile(output, 'w') as archive:
        for name, data in sorted(files.items()):
            entry = ZipInfo(name, date_time=ENTRY_TIMESTAMP)
            entry.external_attr = REGULAR_FILE_MODE << 16
            entry.compress_type = ZIP_DEFLATED
            archive.writestr(entry, data)
    return output.getvalue()


def write_new_bundle(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as target:
        target.write(data)
