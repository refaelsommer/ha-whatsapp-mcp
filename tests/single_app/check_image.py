"""Exercise all ten native workers in a disposable, network-isolated image."""
from contextlib import closing
from pathlib import Path
import json
import subprocess
import sqlite3
import sys
import time

sys.path.insert(0, '/app/single')
from accounts import Accounts, SLOTS
from workers import Workers
from worker_policy import parse_profiles, provision


def wait_for_database(path):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if path.exists():
            with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
                if db.execute("SELECT count(*) FROM sqlite_master WHERE type='table' "
                              "AND name IN ('whatsmeow_device','reactions')").fetchone() == (2,):
                    return
        time.sleep(.1)
    raise AssertionError('Packaged worker did not initialize the WhatsApp database')


root = Path('/data')
accounts = Accounts(root / 'registry')
for idx, ref in enumerate(SLOTS):
    assert accounts.add(f'Disposable {idx}', f'package-{idx}') == ref
fixture = json.dumps({'account': 'person-a', 'grants': []})
profile = {'token': 't' * 48, 'policy': fixture, 'send_recipients': ['123456789@g.us'],
           'cloud_read_identity': True, 'cloud_write_preflight': True}
profiles = parse_profiles(json.dumps({'person-a': profile}))
for bad in [{'person-a': dict(profile, send_recipients=['*'])}, {'person-b': profile}, {'person-a': profile, 'person-b': {
        'token': profile['token'], 'policy': '{"account":"person-b"}'}}]:
    try:
        parse_profiles(json.dumps(bad))
    except ValueError:
        pass
    else:
        raise AssertionError('Invalid worker binding accepted')
env = {'WHATSAPP_MCP_TOKEN': 'legacy-fixture'}
provision(profiles, root / 'account-config', 'person-a', 63000, env)
assert env['WHATSAPP_MCP_ALLOW_RECIPIENTS'] == '123456789@g.us'
assert env['WHATSAPP_MCP_READ_ONLY'] == 'false'
assert env['HA_DOT_CLOUD_READ_IDENTITY'] == env['HA_DOT_CLOUD_WRITE_PREFLIGHT'] == 'true'
provision(profiles, root / 'account-config', 'person-b', 63001, env)
assert env['WHATSAPP_MCP_READ_ONLY'] == 'true' and not env['WHATSAPP_MCP_ALLOW_RECIPIENTS']
assert env['HA_DOT_CLOUD_ENABLED'] == 'false'
workers = Workers(accounts, root / 'workers', profiles=profiles)
try:
    workers.reconcile()
    assert len({w.token for w in workers.running.values()}) == len(SLOTS)
    for idx, ref in enumerate(SLOTS):
        db = root / 'workers' / ref / 'whatsapp.db'
        wait_for_database(db)
        assert db.stat().st_uid == 63000 + idx
    policy = root / 'account-config/person-a/cloud/policy.json'
    assert policy.read_text() == fixture and policy.stat().st_uid == 63000
    assert policy.stat().st_mode & 0o077 == 0
    for uid, expected in [(63000, True), (63001, False)]:
        check = subprocess.run([sys.executable, '-c',
                                'import os,sys; sys.exit(0 if os.access(sys.argv[1], os.R_OK) else 1)',
                                str(policy)], user=uid, group=uid, extra_groups=[])
        assert check.returncode == (0 if expected else 1)
    # An unpaired native database is removable; a retained archive prevents QR-stage deletion.
    ref = SLOTS[-1]
    workers.remove(ref, 'package-9', unpaired=True)
    assert not (workers.storage / ref).exists() and accounts.generation(ref) is None
    assert accounts.generation(SLOTS[-2]) == 'package-8'
    print('All ten native workers initialized separate account-owned databases offline')
finally:
    workers.close()
