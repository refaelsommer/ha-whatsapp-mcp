"""Run inside the candidate image with a disposable /data; no live accounts."""
from pathlib import Path
import sqlite3
import sys
import time

sys.path.insert(0, '/app/single')
from accounts import Accounts
from workers import Workers

root = Path('/data')
accounts = Accounts(root / 'registry')
ref = accounts.add('Disposable fixture', 'package-check')
workers = Workers(accounts, root / 'workers')
try:
    workers.reconcile()
    db = root / 'workers' / ref / 'whatsapp.db'
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        if db.exists():
            with sqlite3.connect(db.as_uri() + '?mode=ro', uri=True) as conn:
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'whatsmeow_device' in tables:
                break
        time.sleep(.1)
    else:
        raise AssertionError('Packaged worker did not initialize the WhatsApp database')
    assert db.stat().st_uid == 63000
    print('Packaged worker initialized account-owned WhatsApp storage')
finally:
    workers.close()
