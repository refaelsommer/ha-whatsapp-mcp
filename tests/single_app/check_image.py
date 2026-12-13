"""Exercise all ten native workers in a disposable, network-isolated image."""
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
import json
import subprocess
import sqlite3
import sys
import time

sys.path.insert(0, '/app/single')
from translation import translate
assert translate('language.native_name') == 'English'
assert translate('language.native_name', 'he') == 'עברית'
from accounts import Accounts, SLOTS
from cloud_catalog import AccountEndpoint
from named_chats import bind, RESOLVE, STATUS
from workers import Workers
from worker_policy import parse_profiles, provision


def verify_context_readback(root):
    from context_readback import cold_read
    from hashlib import sha256
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(dir=root) as folder:
        path = Path(folder) / 'candidate.sqlite'
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript(Path('/app/single/context_v5.sql').read_text())
            db.execute("INSERT INTO schema_meta VALUES ('schema_version','5')")
            db.execute("INSERT INTO chats(account,chat_id,created_at_utc,updated_at_utc) "
                       "VALUES ('person-a','123@s.whatsapp.net','2026-12-13','2026-12-13')")
        cold_read(path, sha256(path.read_bytes()).hexdigest())


def verify_reaction_scope_file(accounts, root):
    from chat_permissions import initialize, set_account_role
    from reaction_scope import publish
    initialize(accounts)
    path = root / 'account-config/person-a/reaction-observation.json'
    set_account_role(accounts,'person-a','package-0','read')
    snapshot = publish(accounts,'person-a',path,63000,None)
    assert json.loads(path.read_text())['all'] and snapshot[2] > time.time()
    assert (path.stat().st_uid, path.stat().st_gid, path.stat().st_mode & 0o777) == (0,63000,0o440)
    set_account_role(accounts,'person-a','package-0','individual')
    with closing(accounts.connect()) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS named_aliases(account,generation,alias,jid,PRIMARY KEY(account,generation,alias))')
    publish(accounts,'person-a',path,63000,snapshot)
    assert not json.loads(path.read_text())['all']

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
verify_context_readback(root)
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
verify_reaction_scope_file(accounts,root)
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
    aliases = []
    routes = []
    for index, ref in enumerate(SLOTS[:2]):
        uid = 63000 + index
        subprocess.run([sys.executable, '-c',
                        "import sqlite3; db=sqlite3.connect('whatsapp.db'); "
                        "db.execute('INSERT INTO chats(jid,name) VALUES(?,?)', ('123456789@g.us','Café 📍')); "
                        "db.commit()"], cwd=workers.storage/ref, user=uid, group=uid, extra_groups=[], check=True)
        grants = {}
        route = bind(AccountEndpoint(ref,{RESOLVE,STATUS,'list_messages'},lambda:[],None),
                     {'token':f'fixture-{index}','named_read_grants':grants},
                     SimpleNamespace(root=root,accounts=accounts))
        resolved = route.call_tool(RESOLVE,{'name':'Cafe\u0301 📍','chat_type':'group'})['structuredContent']
        assert set(resolved)=={'alias'}
        alias = resolved['alias']
        args = {'chat_jid':alias,'limit':1}
        assert route.call_tool('list_messages',args)['structuredContent']=={'error_code':'READ_NOT_GRANTED'}
        now = int(time.time())
        grants[alias] = dict(since=now-60,until=now,expires_at=now+300,max_messages=1)
        assert route.call_tool('list_messages',args)['structuredContent']=={'alias':alias,'messages':[],'since':now-60,'until':now,'next_cursor':None}
        aliases.append(alias)
        routes.append(route)
    assert aliases[0]!=aliases[1]
    for index,route in enumerate(routes):
        assert route.call_tool(STATUS,{'alias':aliases[1-index]})['structuredContent']=={'error_code':'READ_NOT_GRANTED'}
    # An unpaired native database is removable; a retained archive prevents QR-stage deletion.
    ref = SLOTS[-1]
    workers.remove(ref, 'package-9', unpaired=True)
    assert not (workers.storage / ref).exists() and accounts.generation(ref) is None
    assert accounts.generation(SLOTS[-2]) == 'package-8'
    print('All ten native workers initialized separate account-owned databases offline')
finally:
    workers.close()
