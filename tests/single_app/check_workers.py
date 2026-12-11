"""Exercise real process and filesystem boundaries with ten synthetic workers on Linux."""
from contextlib import closing
import os
import sqlite3
from unittest.mock import patch
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from accounts import Accounts, SLOTS
from workers import Workers

with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp)
    base.chmod(0o711)
    accounts = Accounts(base / 'registry')
    for key in SLOTS:
        accounts.add(key, key)
    fake = base / 'fixture'
    fake.write_text('''#!/usr/bin/python3
import os, sqlite3, time
from pathlib import Path
assert 'SUPERVISOR_TOKEN' not in os.environ
store = Path.cwd()
assert Path(os.environ['HA_DOT_WATCH_REGISTRY']) == store.parent.parent / 'account-config' / store.name / 'slack-watch-chats.json'
assert os.environ['HA_DOT_INVOCATION_SEND'] == 'false'
other = store.parent / ('person-b' if store.name == 'person-a' else 'person-a')
with sqlite3.connect(os.environ['DATABASE_URL'].removeprefix('sqlite://')) as db:
    db.execute('CREATE TABLE IF NOT EXISTS runs (uid INTEGER)')
    db.execute('INSERT INTO runs VALUES (?)',(os.getuid(),))
while not other.exists():
    time.sleep(.02)
try:
    list(other.iterdir())
except PermissionError:
    pass
else:
    raise RuntimeError('Sibling directory accessible')
Path('ready').touch()
time.sleep(60)
''')
    fake.chmod(0o755)
    workers = Workers(accounts, base / 'workers', str(fake))
    try:
        workers.reconcile()
        for key in SLOTS:
            for _ in range(100):
                if (workers.storage / key / 'ready').exists():
                    break
                time.sleep(.05)
            else:
                raise RuntimeError('Worker did not initialize: ' + key)
        before_lock = dict(workers.running)
        with closing(accounts.connect()) as locker, locker:
            locker.execute('BEGIN EXCLUSIVE')
            with patch.object(accounts, 'connect', lambda: sqlite3.connect(accounts.database, timeout=0)):
                workers.reconcile()
            assert workers.running == before_lock
        workers.reconcile()
        assert workers.running == before_lock
        a = workers.running['person-a']
        peers = {key: workers.running[key] for key in SLOTS[1:]}
        assert len({w.token for w in workers.running.values()}) == len(SLOTS)
        assert len({w.port for w in workers.running.values()}) == len(SLOTS)
        marker = workers.storage / 'person-a' / 'ready'
        marker.unlink()
        scratch = workers.storage / 'person-a' / 'media-tmp'
        stale = scratch / 'wa-upload-interrupted'
        stale.touch()
        preserve = scratch / 'unrelated'
        preserve.touch()
        peer_file = workers.storage / 'person-b' / 'media-tmp' / 'wa-media-active'
        peer_file.touch()
        a.process.kill()
        a.process.wait()
        workers.reconcile()
        assert 'person-a' not in workers.running and all(w.process.poll() is None for w in peers.values())
        time.sleep(2.1)
        workers.reconcile()
        assert workers.running['person-a'].process.pid != a.process.pid
        for _ in range(100):
            if marker.exists():
                break
            time.sleep(.05)
        assert marker.exists()
        assert not stale.exists() and preserve.exists() and peer_file.exists()
        assert all(workers.running[key] is worker and worker.process.poll() is None
                   for key, worker in peers.items())
    finally:
        workers.close()
