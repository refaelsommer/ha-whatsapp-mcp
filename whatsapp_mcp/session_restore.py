"""Stage an offline legacy session in private storage before worker activation."""
from contextlib import closing
import hashlib
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile


def stage_session(source, staging, reference, expected_digest, expected_device):
    """Source is a stopped, verified backup, never a live worker's database.

    The staging root belongs to the operator and is separate from worker storage.
    The caller supplies the digest and paired device identity from the reviewed
    backup manifest. This operation never registers an account or dispatches work.
    """
    if reference not in ('person-a', 'person-b') or not expected_device:
        raise ValueError('Invalid migration identity')
    if not re.fullmatch('[0-9a-f]{64}', expected_digest):
        raise ValueError('Invalid backup digest')
    source = Path(source)
    def check_sidecars():
        if any(os.path.lexists(str(source) + suffix) for suffix in ('-wal', '-shm', '-journal')):
            raise ValueError('Backup must be checkpointed before restoring')
    check_sidecars()
    target_dir = Path(staging) / reference
    target_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    if target_dir.is_symlink() or target_dir.stat().st_mode & 0o077:
        raise ValueError('Private staging directory required')
    destination = target_dir / 'whatsapp.db'
    with tempfile.NamedTemporaryFile(dir=target_dir, prefix='.restore-', delete=False) as output:
        scratch = Path(output.name)
    try:
        digest = hashlib.sha256()
        with os.fdopen(os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as original:
            if not stat.S_ISREG(os.fstat(original.fileno()).st_mode):
                raise ValueError('Regular backup file required')
            with scratch.open('wb') as output:
                for chunk in iter(lambda: original.read(1024 * 1024), b''):
                    digest.update(chunk)
                    output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
        check_sidecars()
        if digest.hexdigest() != expected_digest:
            raise ValueError('Backup digest mismatch')
        uri = scratch.resolve().as_uri() + '?mode=ro&immutable=1'
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.execute('PRAGMA trusted_schema=OFF')
            if db.execute('PRAGMA integrity_check').fetchmany(2) != [('ok',)]:
                raise ValueError('Session integrity check failed')
            if db.execute('PRAGMA foreign_key_check').fetchone():
                raise ValueError('Session foreign-key check failed')
            archive_tables = {row[0] for row in db.execute(
                "SELECT name FROM sqlite_schema WHERE type='table' "
                "AND name IN ('chats','messages','receipts','poll_votes')")}
            if archive_tables != {'chats', 'messages', 'receipts', 'poll_votes'}:
                raise ValueError('Backup is missing WhatsApp archive tables')
            if db.execute("SELECT type FROM sqlite_schema WHERE name='whatsmeow_device'").fetchall() != [('table',)]:
                raise ValueError('Missing paired device table')
            if db.execute('SELECT jid FROM whatsmeow_device').fetchmany(2) != [(expected_device,)]:
                raise ValueError('Backup device does not match target')
        # Atomic, no replacement of any existing staging result, even on retries.
        os.link(scratch, destination)
        return destination
    finally:
        scratch.unlink(missing_ok=True)


def prepare_worker(root, reference, digest, device):
    """Copy a staged database to a vacant reserved slot without registering it."""
    import json
    from accounts import Accounts, SLOTS
    from runtime_config import worker_uid

    if reference not in SLOTS[:2]:
        raise ValueError('Expected a reserved migration slot')
    if json.loads((root / 'options.json').read_text()).get('reserve_existing_accounts') is not True:
        raise ValueError('Reserve migration slots before preparing workers')
    registry = Accounts(root / 'registry', reserve_legacy=True)
    if registry.generation(reference) is not None or reference in registry.deleting():
        raise ValueError('Target slot already in use')
    storage = root / 'workers'
    target = storage / reference
    target.mkdir(mode=0o700)  # Exclusive even if another restore is in progress.
    source = root / 'session-staging' / reference / 'whatsapp.db'
    try:
        destination = stage_session(source, storage, reference, digest, device)
        uid = worker_uid(reference)
        os.chown(destination, uid, uid)
        fd = os.open(target, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except Exception:
        # Only this invocation created the directory. A crash leaves it occupied
        # and a later run refuses it until the operator has inspected it.
        (target / 'whatsapp.db').unlink(missing_ok=True)
        target.rmdir()
        raise
    return destination


def main():
    import argparse
    import json
    import sys

    parser = argparse.ArgumentParser(description='Stage one checkpointed account backup offline')
    parser.add_argument('reference', choices=('person-a', 'person-b'))
    parser.add_argument('source', type=Path)
    parser.add_argument('--prepare-worker', action='store_true',
                        help='Copy the verified staged session into a vacant reserved worker slot')
    args = parser.parse_args()
    try:
        manifest = json.loads(sys.stdin.buffer.read(4097))
        if (not isinstance(manifest, dict) or set(manifest) != {'reference', 'sha256', 'device'}
                or manifest['reference'] != args.reference
                or not all(isinstance(v, str) and 0 < len(v) <= 512 for v in manifest.values())):
            raise ValueError()
        if args.prepare_worker:
            root = Path('/data')
            if args.source != root / 'session-staging' / args.reference / 'whatsapp.db':
                raise ValueError('Expected the staged session path')
            prepare_worker(root, args.reference, manifest['sha256'], manifest['device'])
        else:
            stage_session(args.source, '/data/session-staging', args.reference,
                          manifest['sha256'], manifest['device'])
    except (OSError, ValueError, sqlite3.Error):
        parser.exit(1, 'Session staging failed. Check the backup, manifest and staging directory.\n')
    print(('Worker database prepared for ' if args.prepare_worker else 'Session staged for ') + args.reference)


if __name__ == '__main__':
    main()
