"""Exercise all ten native workers in a disposable, network-isolated image."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import time

sys.path.insert(0, '/app/single')
from accounts import Accounts, SLOTS
from workers import Workers


def wait_for_database(path):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if path.exists():
            with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                              "AND name='whatsmeow_device'").fetchone():
                    return
        time.sleep(.1)
    raise AssertionError('Packaged worker did not initialize the WhatsApp database')


root = Path('/data')
accounts = Accounts(root / 'registry')
for idx, ref in enumerate(SLOTS):
    assert accounts.add(f'Disposable {idx}', f'package-{idx}') == ref
workers = Workers(accounts, root / 'workers')
try:
    workers.reconcile()
    assert len({w.token for w in workers.running.values()}) == len(SLOTS)
    for idx, ref in enumerate(SLOTS):
        db = root / 'workers' / ref / 'whatsapp.db'
        wait_for_database(db)
        assert db.stat().st_uid == 63000 + idx
    print('All ten native workers initialized separate account-owned databases offline')
finally:
    workers.close()
