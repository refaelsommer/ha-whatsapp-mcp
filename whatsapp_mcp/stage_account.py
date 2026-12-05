"""Stage one stopped account's session, aliases and settled job ledgers on HA."""
import argparse
import hashlib
import json
import os
import shutil
from pathlib import Path
import tempfile

from alias_restore import stage_aliases, unique
from media_restore import stage as stage_media
from session_snapshot import snapshot_session
from slack_signal import parse_watches


def digest(path):
    checksum = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            checksum.update(chunk)
    return checksum.hexdigest()


def stage_account(source, staging, ref, device):
    if ref not in ('person-a', 'person-b'):
        raise ValueError('Expected a reserved slot')
    options = json.loads((source / 'options.json').read_bytes(), object_pairs_hook=unique)
    policy = json.loads(options['cloud_endpoint_policy'], object_pairs_hook=unique)
    if policy.get('account') != ref:
        raise ValueError('Source policy belongs to another slot')
    staging.mkdir(mode=0o700, parents=True, exist_ok=True)
    if staging.is_symlink() or staging.stat().st_mode & 0o077:
        raise ValueError('Private staging root required')
    target = staging / ref
    if os.path.lexists(target):
        raise ValueError('Staging slot occupied')
    with tempfile.TemporaryDirectory(dir=staging) as scratch:
        root = Path(scratch)
        # SQLite may create a shared-memory sidecar when recovering a WAL.
        # Keep the stopped source mount read-only and recover a private copy.
        working = root / 'source'
        working.mkdir(mode=0o700)
        for suffix in ('', '-wal', '-journal'):
            original = source / 'store' / ('whatsapp.db' + suffix)
            if not suffix or original.exists():
                if original.is_symlink() or not original.is_file():
                    raise ValueError('Expected regular session file')
                shutil.copyfile(original, working / original.name)
        session = snapshot_session(working / 'whatsapp.db', root, ref, device)
        aliases = source / 'slack-watch-chats.json'
        manifest = dict(reference=ref, sha256=digest(aliases), watches=parse_watches(
            options.get('slack_watch_chat', ''), options.get('slack_watch_chats', '')))
        stage_aliases(aliases, root, ref, manifest)
        if options.get('cloud_media_enabled') is True:
            media = source / 'cloud-media'
            stage_media(root, media, ref, dict(reference=ref,
                drive_sha256=digest(media / 'drive-jobs.sqlite'),
                media_sha256=digest(media / 'ledger' / 'media.sqlite3')))
        # The destination is always nonempty after publication. A concurrent
        # publisher cannot replace it with its own nonempty account directory.
        (root / ref).rename(target)
    return dict(reference=ref, session_sha256=session, aliases_sha256=manifest['sha256'])


if __name__ == '__main__':
    import sys
    import sqlite3
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', choices=('person-a', 'person-b'))
    parser.add_argument('source', type=Path)
    parser.add_argument('staging', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        result = stage_account(args.source, args.staging, args.reference, sys.stdin.readline(256).strip())
    except (ValueError, KeyError, OSError, sqlite3.Error):
        parser.exit(1, 'Account staging failed. Verify source identity, offline files and job settlement.\n')
    print(json.dumps(result))
