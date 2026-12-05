"""Start two real account-local Drive coordinators with offline provider sockets."""
import json
import os
from pathlib import Path
import socket
import sys
import time

sys.path.insert(0, '/app/single')
from worker_media import launch
from worker_policy import parse_profiles
from workers import Workers

children = []
sockets = []
try:
    for index, ref in enumerate(('person-a', 'person-b')):
        uid = 63000 + index
        slot = Path('/data') / ref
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
finally:
    for child in children:
        Workers._stop_media(child)
    for provider in sockets:
        provider.close()
assert all(child.returncode == 0 for child in children)
