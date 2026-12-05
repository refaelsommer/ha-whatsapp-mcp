"""Exercise all ten native workers in a disposable, network-isolated image."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import time

sys.path.insert(0, '/app/single')
from accounts import Accounts, SLOTS
from workers import Workers
from dashboard import account_health


def wait_for_database(path, worker):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if worker.process.poll() is not None:
            raise AssertionError((path.parent / 'worker-test.log').read_text()[-2000:])
        if path.exists():
            with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                              "AND name='whatsmeow_device'").fetchone():
                    if account_health(worker) in ('Awaiting QR scan', 'Signed out'):
                        return
        time.sleep(.1)
    raise AssertionError('Packaged worker did not initialize the WhatsApp database')


root = Path('/data')
accounts = Accounts(root / 'registry')
for idx, ref in enumerate(SLOTS):
    assert accounts.add(f'Disposable {idx}', f'package-{idx}') == ref
# Only synthetic, unpaired accounts run in this network-isolated test.
launcher = Path('/tmp/package-test-worker')
launcher.write_text('#!/bin/sh\nexec /usr/local/bin/whatsapp-mcp 2>worker-test.log\n')
launcher.chmod(0o755)
workers = Workers(accounts, root / 'workers', binary=str(launcher))
try:
    workers.reconcile()
    assert len({w.token for w in workers.running.values()}) == len(SLOTS)
    for idx, ref in enumerate(SLOTS):
        db = root / 'workers' / ref / 'whatsapp.db'
        wait_for_database(db, workers.running[ref])
        assert db.stat().st_uid == 63000 + idx
    survivors = {ref: w.process for ref, w in workers.running.items() if ref != SLOTS[-1]}
    crashed = workers.running[SLOTS[-1]].process
    crashed.kill()
    crashed.wait(timeout=10)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        workers.reconcile()
        replacement = workers.running.get(SLOTS[-1])
        if replacement and replacement.process is not crashed:
            wait_for_database(db, replacement)
            break
        time.sleep(.1)
    else:
        raise AssertionError('Crashed native worker did not restart')
    assert all(workers.running[ref].process is proc and proc.poll() is None
               for ref, proc in survivors.items())
    print('Ten isolated native worker databases initialized; nine workers survived peer restart')
finally:
    workers.close()
