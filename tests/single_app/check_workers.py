"""Exercise real process and filesystem boundaries with two synthetic workers on Linux."""
import os
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'candidates/single_app'))
from accounts import Accounts
from workers import Workers

with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp)
    base.chmod(0o711)
    accounts = Accounts(base / 'registry')
    for key in ('a', 'b'):
        accounts.add(key, key)
    fake = base / 'fixture'
    fake.write_text('''#!/usr/bin/python3
import os, sqlite3, time
from pathlib import Path
assert 'SUPERVISOR_TOKEN' not in os.environ
store = Path.cwd()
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
        for key in ('person-a', 'person-b'):
            for _ in range(100):
                if (workers.storage / key / 'ready').exists():
                    break
                time.sleep(.05)
            else:
                raise RuntimeError('Worker did not initialize: ' + key)
        a, b = workers.running.values()
        assert a.token != b.token and a.port != b.port
        a.process.kill()
        a.process.wait()
        workers.reconcile()
        assert 'person-a' not in workers.running and b.process.poll() is None
        time.sleep(2.1)
        workers.reconcile()
        assert workers.running['person-a'].process.pid != a.process.pid
        assert workers.running['person-b'] is b
    finally:
        workers.close()
