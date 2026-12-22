"""Start two real account-local Drive coordinators with offline provider sockets."""
import hashlib
import sqlite3
from contextlib import closing
import json
import os
from pathlib import Path
import socket
import sys
import time

sys.path.insert(0, '/app/single')
from media_admission_config import parse_media_admission_config
from media_ledger import MediaLedger
from media_provider import _UnixHTTP
from media_restore import stage, prepare_worker
from worker_media import launch, standing_profile
from worker_policy import parse_profiles
from workers import Workers

root = Path('/data')
(root / 'options.json').write_text('{"reserve_existing_accounts":true}')
(root / 'account-config').mkdir(mode=0o711)
jobs = {}
children = []
sockets = []
try:
    for index, ref in enumerate(('person-a', 'person-b')):
        uid = 63000 + index
        slot = root / 'account-config' / ref
        slot.mkdir(mode=0o710)
        os.chown(slot, 0, uid)
        recipient = str(index + 1) + '@g.us'
        config = dict(version=2, quota=1024, reserve=67108864,
                      policy=dict(account=ref, approval='fixture', recipients=[recipient], starts=1,
                                  expires=2000000000, max_file_bytes=1024, job_seconds=60,
                                  max_active_jobs=1, caption_prefix=''))
        media = dict(config=config, drive=dict(folder_id='fixture', client_id='fixture',
                                               client_secret='fixture', refresh_token='fixture'))
        profile = dict(token=str(index+1)*48, policy=json.dumps(dict(account=ref)),
                       send_recipients=[recipient], media=media)
        parse_profiles(json.dumps({ref:profile}))
        try:
            parse_profiles(json.dumps({ref:dict(profile, send_recipients=[])}))
        except ValueError:
            pass
        else:
            raise AssertionError('Media recipient exceeded worker permissions')
        backup = root / ('backup-' + ref)
        backup.mkdir(mode=0o700)
        ledger = MediaLedger(backup / 'ledger')
        args = dict(request_key='fixture', recipient=recipient, filename='sample.bin',
                    mime_type='application/octet-stream', caption='', size=1, sha256='1'*64)
        policy = parse_media_admission_config(json.dumps(config).encode(), ref).scope
        job = ledger.begin_admitted(policy, args)[0]['job']
        jobs[ref] = job
        receipt = 'receipt_' + ref
        with ledger.db:
            ledger.db.execute("UPDATE transfers SET state='succeeded', receipt=? WHERE job=?", (receipt, job))
        ledger.close()
        with closing(sqlite3.connect(backup / 'drive-jobs.sqlite')) as db, db:
            db.execute('CREATE TABLE jobs(job TEXT PRIMARY KEY,args TEXT,file_id TEXT,session TEXT,state TEXT)')
            db.execute("INSERT INTO jobs VALUES (?,?,?,NULL,'deleted')", (job, json.dumps(args), 'fixture'))
        manifest = dict(reference=ref,
                        media_sha256=hashlib.sha256((backup/'ledger/media.sqlite3').read_bytes()).hexdigest(),
                        drive_sha256=hashlib.sha256((backup/'drive-jobs.sqlite').read_bytes()).hexdigest())
        stage(root / 'session-staging', backup, ref, manifest)
        prepare_worker(root, ref, manifest)
        child = launch(slot, ref, uid, media)
        children.append(child)
        directory = slot / 'cloud-media'
        provider = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sockets.append(provider)
        provider.bind(str(directory / 'provider.sock'))
        os.chown(directory / 'provider.sock',uid,uid)
        (directory / 'provider.sock').chmod(0o600)
        provider.listen()
        deadline = time.monotonic()+15
        while not (directory / 'rpc.sock').is_socket():
            assert child.poll() is None and time.monotonic() < deadline
            time.sleep(.05)
        for path in ('rpc.sock', 'drive-jobs.sqlite', 'ledger/media.sqlite3'):
            assert (directory / path).stat().st_uid == uid
    # A writable third slot has no Drive profile and no permanent recipients.
    # The real registry peer may stage a declared file, the worker UID may not.
    import subprocess
    ref, uid = 'person-c', 63002
    slot = root / 'account-config' / ref
    slot.mkdir(mode=0o710)
    os.chown(slot, 0, uid)
    child = launch(slot, ref, uid, standing_profile(ref), standing_key=os.urandom(32).hex())
    children.append(child)
    directory = slot / 'cloud-media'
    provider = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sockets.append(provider)
    provider.bind(str(directory / 'provider.sock'))
    os.chown(directory / 'provider.sock', uid, uid)
    (directory / 'provider.sock').chmod(0o600)
    provider.listen()
    deadline = time.monotonic()+15
    while not (directory / 'rpc.sock').is_socket():
        assert child.poll() is None and time.monotonic() < deadline
        time.sleep(.05)
    from drive_admin import media_call
    args = dict(args, recipient='9@g.us', request_key='third')
    denied = """import sys,json
sys.path.insert(0,'/app/single')
from drive_admin import media_call
try: media_call('person-c','approved_media_begin',json.loads(sys.argv[1]))
except PermissionError: sys.exit(0)
sys.exit(1)"""
    subprocess.run([sys.executable, '-B', '-c', denied, json.dumps(args)],
                   user=uid, group=uid, extra_groups=[], check=True)
    staged = media_call(ref, 'approved_media_begin', args)
    assert staged['state'] == 'receiving'
    assert media_call(ref, 'media_cancel', dict(job=staged['job']))['state'] == 'cancelled'
    # Observe the fields returned by each packaged coordinator over its real Unix socket.
    with closing(sqlite3.connect(root/'account-config/person-a/cloud-media/drive-jobs.sqlite')) as db, db:
        db.execute('INSERT INTO fetch_progress VALUES (?,?)', (jobs['person-a'], 1))
    for ref in jobs:
        for owner, job in jobs.items():
            rpc = _UnixHTTP(root/'account-config'/ref/'cloud-media/rpc.sock', 3)
            try:
                rpc.request('POST', '/v2/call', json.dumps(dict(tool='drive_status', arguments=dict(job=job))),
                            {'Content-Type':'application/json'})
                response = rpc.getresponse()
                result = json.loads(response.read())
                if ref == owner:
                    expected = dict(
                        job=job, declared_bytes=1, receipt='receipt_' + ref, media_state='succeeded', drive_state='deleted')
                    if ref == 'person-a':
                        expected.update(ha_fetch_bytes=1, ha_fetch_percent=100)
                    assert response.status == 200 and result['result'] == expected
                else:
                    assert response.status == 400 and 'result' not in result
            finally:
                rpc.close()
finally:
    for child in children:
        Workers._stop_media(child)
    for provider in sockets:
        provider.close()
assert all(child.returncode == 0 for child in children)
