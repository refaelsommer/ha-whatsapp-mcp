"""Normalize a stopped legacy worker's SQLite session before private staging."""
import argparse
from contextlib import closing
import hashlib
import os
from pathlib import Path
import sqlite3
import tempfile

from session_restore import stage_session


def snapshot_session(source, staging, reference, device):
    """Include committed WAL frames, then verify the exact standalone database."""
    source = Path(source).resolve(strict=True)
    staging = Path(staging)
    staging.mkdir(mode=0o700, parents=True, exist_ok=True)
    if staging.is_symlink() or staging.stat().st_mode & 0o077:
        raise ValueError('Private staging root required')
    with tempfile.TemporaryDirectory(dir=staging) as tmp:
        destination = Path(tmp) / 'snapshot'
        with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('PRAGMA trusted_schema=OFF')
            with closing(sqlite3.connect(destination)) as snapshot:
                db.backup(snapshot)
                if snapshot.execute('PRAGMA journal_mode=DELETE').fetchone() != ('delete',):
                    raise ValueError('Snapshot is not standalone')
        # Some SQLite builds retain empty sidecars even after the final close.
        # Only move the closed, committed backup database into the review step.
        standalone = destination.rename(Path(tmp) / 'standalone')
        with standalone.open('rb') as stream:
            checksum = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                checksum.update(chunk)
            digest = checksum.hexdigest()
        stage_session(standalone, staging, reference, digest, device)
        return digest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', choices=('person-a', 'person-b'))
    parser.add_argument('source', type=Path)
    parser.add_argument('staging', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    import sys
    try:
        digest = snapshot_session(args.source, args.staging, args.reference, sys.stdin.readline(256).strip())
    except (OSError, ValueError, sqlite3.Error):
        parser.exit(1, 'Unable to verify and stage the session snapshot.\n')
    print(digest)
