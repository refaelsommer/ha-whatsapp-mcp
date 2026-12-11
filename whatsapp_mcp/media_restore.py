"""Copy reviewed, settled Drive and media ledgers from an offline account backup."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import sys
import tempfile


def copy_database(source, destination, digest):
    def offline():
        if any(os.path.lexists(str(source) + suffix) for suffix in ('-wal', '-shm', '-journal')):
            raise ValueError('Checkpointed offline ledger required')
    offline()
    checksum = hashlib.sha256()
    fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as original, destination.open('xb') as copy:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError('Regular ledger required')
        os.fchmod(copy.fileno(), 0o600)
        for chunk in iter(lambda: original.read(1024 * 1024), b''):
            checksum.update(chunk)
            copy.write(chunk)
        copy.flush()
        os.fsync(copy.fileno())
    offline()
    if checksum.hexdigest() != digest:
        raise ValueError('Ledger digest mismatch')


def stage(root, source, reference, manifest):
    if (reference not in ('person-a', 'person-b') or not isinstance(manifest, dict)
            or set(manifest) != {'reference', 'drive_sha256', 'media_sha256'}
            or manifest['reference'] != reference):
        raise ValueError('Invalid ledger manifest')
    target = root / reference / 'cloud-media'
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if target.parent.is_symlink() or target.parent.stat().st_mode & 0o077 or target.exists():
        raise ValueError('Vacant private staging destination required')
    temp = Path(tempfile.mkdtemp(dir=target.parent))
    try:
        (temp / 'ledger').mkdir(mode=0o700)
        for path, field in [('ledger/media.sqlite3','media_sha256'), ('drive-jobs.sqlite','drive_sha256')]:
            copy_database(source / path, temp / path, manifest[field])
        uri = (temp / 'ledger/media.sqlite3').resolve().as_uri() + '?mode=ro&immutable=1'
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.execute('PRAGMA trusted_schema=OFF')
            drive = (temp / 'drive-jobs.sqlite').resolve().as_uri() + '?mode=ro&immutable=1'
            db.execute('ATTACH DATABASE ? AS drive', (drive,))
            for schema in ('main', 'drive'):
                if db.execute(f'PRAGMA {schema}.integrity_check').fetchall() != [('ok',)]:
                    raise ValueError('Ledger integrity check failed')
            if db.execute("""SELECT 1 FROM transfers WHERE account IS NOT ?
                OR state IS NULL OR state NOT IN ('succeeded','cancelled','expired','interrupted')
                OR (state='succeeded' AND coalesce(receipt,'')='') LIMIT 1""", (reference,)).fetchone():
                raise ValueError('Account or media outcome requires reconciliation')
            if db.execute("""SELECT 1 FROM drive.jobs d LEFT JOIN main.transfers t ON t.job=d.job
                WHERE d.state IS NOT 'deleted' OR d.session IS NOT NULL OR t.state IS NOT 'succeeded'
                LIMIT 1""").fetchone():
                raise ValueError('Drive transfer or cleanup requires reconciliation')
        temp.rename(target)
    finally:
        if temp.exists():
            shutil.rmtree(temp)
    return target


def prepare_worker(root, ref, manifest):
    from accounts import Accounts, SLOTS
    from runtime_config import worker_uid

    if ref not in SLOTS[:2] or json.loads((root / 'options.json').read_text()).get('reserve_existing_accounts') is not True:
        raise ValueError('Expected reserved migration slot')
    accounts = Accounts(root / 'registry', reserve_legacy=True)
    if accounts.generation(ref) is not None or ref in accounts.deleting():
        raise ValueError('Target slot already in use')
    slot = root / 'account-config' / ref
    slot.mkdir(mode=0o700, parents=True, exist_ok=True)
    if slot.is_symlink() or slot.stat().st_mode & 0o027:
        raise ValueError('Unsafe worker configuration directory')
    target = slot / 'cloud-media'
    if os.path.lexists(target):
        raise ValueError('Media directory already exists')
    uid = worker_uid(ref)
    source = root / 'session-staging' / ref / 'cloud-media'
    with tempfile.TemporaryDirectory(dir=slot) as tmp:
        prepared = stage(Path(tmp), source, ref, manifest)
        for path in ('drive-jobs.sqlite', 'ledger/media.sqlite3', 'ledger', '.'):
            os.chown(prepared / path, uid, uid)
        prepared.rename(target)
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', choices=('person-a', 'person-b'))
    parser.add_argument('source', type=Path)
    parser.add_argument('--prepare-worker', action='store_true')
    args = parser.parse_args()
    try:
        root = Path('/data')
        manifest = json.load(sys.stdin)
        if args.prepare_worker:
            if args.source != root / 'session-staging' / args.reference / 'cloud-media':
                raise ValueError('Expected staged media directory')
            prepare_worker(root, args.reference, manifest)
        else:
            stage(root / 'session-staging', args.source, args.reference, manifest)
    except (OSError, ValueError, sqlite3.Error):
        parser.exit(1, 'Media staging failed. Review offline backups and outstanding jobs.\n')
    print('Settled ledgers staged for ' + args.reference)
