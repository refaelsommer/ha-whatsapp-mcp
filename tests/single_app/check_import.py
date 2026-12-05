"""Run the reserved-slot import and verify access as each packaged worker UID."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, '/app/single')
from accounts import Accounts
from alias_restore import prepare_aliases, stage_aliases
from register_restore import register
from session_restore import prepare_worker, stage_session
from workers import Workers

root = Path('/data')
(root / 'options.json').write_text('{"reserve_existing_accounts":true}')
registry = Accounts(root / 'registry', reserve_legacy=True)
profiles = {}
workers = Workers(registry, root / 'workers', binary='/bin/sleep')
for idx, ref in enumerate(('person-a', 'person-b')):
    device = 'synthetic-' + ref
    backup = root / (ref + '.db')
    with closing(sqlite3.connect(backup)) as db, db:
        db.execute('CREATE TABLE whatsmeow_device(jid TEXT)')
        db.execute('INSERT INTO whatsmeow_device VALUES (?)', (device,))
        for table in ('chats', 'messages', 'receipts', 'poll_votes'):
            db.execute(f'CREATE TABLE {table}(id TEXT)')
    digest = hashlib.sha256(backup.read_bytes()).hexdigest()
    stage_session(backup, root / 'session-staging', ref, digest, device)
    prepare_worker(root, ref, digest, device)
    aliases = root / (ref + '.json')
    aliases.write_text(json.dumps({'AUTO_FIXTURE': str(idx + 1) + '@g.us'}))
    alias_digest = hashlib.sha256(aliases.read_bytes()).hexdigest()
    manifest = dict(reference=ref, sha256=alias_digest, watches={})
    stage_aliases(aliases, root / 'session-staging', ref, manifest)
    prepare_aliases(root, ref, manifest)
    register(root, ref, f'Person {chr(65 + idx)}', dict(reference=ref,
             session_sha256=digest, aliases_sha256=alias_digest))
    profiles[ref] = dict(token=chr(65 + idx)*48, policy=json.dumps(dict(account=ref, grants=[])))

# Probe through the actual worker launcher, after it sets cwd, UID, groups and policy.
probe = Path('/tmp/import-worker-probe')
probe.write_text("""#!/usr/bin/env python3
import json, os, sqlite3
from pathlib import Path
ref = os.environ['HA_DOT_SINGLE_APP_ACCOUNT']
peer = 'person-b' if ref == 'person-a' else 'person-a'
with sqlite3.connect('file:whatsapp.db?mode=ro', uri=True) as db:
    assert db.execute('SELECT jid FROM whatsmeow_device').fetchone() == ('synthetic-' + ref,)
alias = Path(os.environ['HA_DOT_WATCH_REGISTRY'])
expected = '1@g.us' if ref == 'person-a' else '2@g.us'
assert json.loads(alias.read_bytes())['AUTO_FIXTURE'] == expected
for path in (Path.cwd().parent / peer / 'whatsapp.db', alias.parent.parent / peer / alias.name):
    try:
        path.read_bytes()
    except PermissionError:
        continue
    raise AssertionError('Peer file was readable')
""")
probe.chmod(0o755)
workers.binary = str(probe)
workers.profiles = profiles
workers.reconcile()
try:
    assert len(workers.running) == 2
    for worker in workers.running.values():
        assert worker.process.wait(timeout=10) == 0
finally:
    workers.close()
