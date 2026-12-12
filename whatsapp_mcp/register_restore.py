"""Register a prepared account at cutover, after its legacy worker has stopped."""
from runtime_config import LEGACY_SLOTS
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from backup_files import open_regular_backup, stream_digest
import sys

from accounts import Accounts
from runtime_config import worker_uid


def verify_file(path, digest, uid):
    with open_regular_backup(path) as stream:
        info = os.fstat(stream.fileno())
        if info.st_uid != uid or info.st_mode & 0o077:
            raise ValueError('Invalid worker file ownership or permissions')
        if stream_digest(stream) != digest:
            raise ValueError('Prepared file differs from reviewed backup')


def register(root, ref, name, manifest):
    if (ref not in LEGACY_SLOTS or not isinstance(manifest, dict)
            or set(manifest) != {'reference', 'session_sha256', 'aliases_sha256'}
            or manifest['reference'] != ref or not isinstance(name, str)
            or not 1 <= len(name.strip()) <= 64):
        raise ValueError('Invalid migration registration')
    for key in ('session_sha256', 'aliases_sha256'):
        if not isinstance(manifest[key], str) or not re.fullmatch('[0-9a-f]{64}', manifest[key]):
            raise ValueError('Invalid manifest digest')
    if json.loads((root / 'options.json').read_text()).get('reserve_existing_accounts') is not True:
        raise ValueError('Migration slots must be reserved')
    registry = Accounts(root / 'registry', reserve_legacy=True)
    generation = 'migration-' + hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    name = name.strip()
    with closing(registry.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM deleting WHERE ref=?', (ref,)).fetchone():
            raise ValueError('Slot is being deleted')
        row = db.execute('SELECT name,request_key FROM accounts WHERE ref=?', (ref,)).fetchone()
        if row == (name, generation):
            return
        if row:
            raise ValueError('Slot already occupied')
        uid = worker_uid(ref)
        directory = root / 'workers' / ref
        if {path.name for path in directory.iterdir()} != {'whatsapp.db'}:
            raise ValueError('Expected only an offline database')
        verify_file(directory / 'whatsapp.db', manifest['session_sha256'], uid)
        verify_file(root / 'account-config' / ref / 'slack-watch-chats.json', manifest['aliases_sha256'], uid)
        db.execute('INSERT INTO accounts VALUES (?, ?, ?)', (ref, name, generation))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', choices=LEGACY_SLOTS)
    parser.add_argument('name')
    args = parser.parse_args()
    try:
        register(Path('/data'), args.reference, args.name, json.load(sys.stdin))
    except (ValueError, OSError, sqlite3.Error):
        parser.exit(1, 'Registration failed. Check the reserved slot and reviewed manifest.\n')
    print('Registered ' + args.reference)
