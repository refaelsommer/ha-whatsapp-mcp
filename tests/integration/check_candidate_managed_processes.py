"""Fresh candidate container only: real su-exec and private runtime ownership.

Run with --network none and a disposable /data tmpfs. Never starts WhatsApp or
opens a gate. Uses synthetic aliases and a blocked synthetic Slack configuration.
"""
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time

from invocation_registry import migrate_registry,load_registry
from maintenance_supervisor import MaintenanceChild
from invocation_supervisor import InvocationChild
from managed_runtime import finish_managed_children

UID=GID=65532


def unprivileged(code,*args):
    result=subprocess.run(['su-exec',f'{UID}:{GID}','python3','-c',code,*map(str,args)],
        env={'PATH':os.environ.get('PATH','/usr/local/bin:/usr/bin:/bin'),'PYTHONPATH':'/'},
        stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
    if result.returncode or result.stdout:
        # Do not propagate subprocess output containing private state.
        raise AssertionError('Unprivileged fixture check failed')


def identity(process):
    rows=Path(f'/proc/{process.pid}/status').read_text().splitlines()
    for name,expected in (('Uid:',UID),('Gid:',GID)):
        values=next(row.split()[1:] for row in rows if row.startswith(name))
        assert values==[str(expected)]*4,'Child did not drop runtime identity'


def main():
    assert os.geteuid()==0,'Fixture requires root in a disposable candidate container'
    assert len(sys.argv)==2 and sys.argv[1] in ('a','b')
    account='person-'+sys.argv[1]
    data=Path('/data');assert data.is_dir() and not list(data.iterdir()),'Fresh /data required'
    original_mode=data.stat().st_mode&0o777
    assert original_mode==0o755,'Runtime must traverse /data without write permission'
    store=data/'store';store.mkdir(mode=0o700);os.chown(store,UID,GID)
    # Stage on the destination filesystem: /data is a separate tmpfs in CI.
    # An atomic rename from /tmp would fail with EXDEV before runtime tests.
    with tempfile.TemporaryDirectory(prefix='managed-bootstrap-',dir=data) as temporary:
        bootstrap=Path(temporary);os.chown(bootstrap,UID,GID)
        unprivileged("from cloud_maintenance_provision import initialize; from maintenance_daemon import component_roles; import sys; initialize(sys.argv[1],sys.argv[2],component_roles(publisher=True))",bootstrap/'state',account)
        # Root setup moves only this newly initialized fixture tree into the fixed
        # runtime path; production installation/cutover is not exercised here.
        os.rename(bootstrap/'state',data/'cloud-maintenance')
    legacy=data/'slack-watch-chats.json'
    raw=b'{"AUTO_EXISTING":"1@s.whatsapp.net"}\n'
    legacy.write_bytes(raw);legacy.chmod(0o600);os.chown(legacy,UID,GID)
    registry=store/'invocation-registry'
    target=migrate_registry(legacy,registry,account,hashlib.sha256(raw).hexdigest(),UID,GID)
    assert load_registry(registry,account,uid=UID)==target
    unprivileged("from pathlib import Path\ntry: Path('/data/forbidden').write_text('x')\nexcept PermissionError: pass\nelse: raise AssertionError('Unexpected /data write permission')")
    event=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM)
    event.bind(str(store/'dot-events.sock'));os.chown(store/'dot-events.sock',UID,GID);(store/'dot-events.sock').chmod(0o600)
    controller=publisher=None
    try:
        controller=MaintenanceChild(account,UID,GID,publisher=True)
        identity(controller.process)
        config={'webhook':'https://hooks.slack.com/services/T/B/fixture','bot_token':'','channel':'',
            'watch_chat':'','watch_map':'','account_label':'PERSON_'+sys.argv[1].upper()}
        publisher=InvocationChild(account,UID,GID,config,event)
        identity(publisher.process);assert event.fileno()==-1,'Parent retained receive descriptor'
        controller.check();publisher.check()
        with socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as sender:
            sender.sendto(b'INVOKE:2@s.whatsapp.net',str(store/'dot-events.sock'))
        deadline=time.monotonic()+5;count=0
        while time.monotonic()<deadline:
            with sqlite3.connect(f'file:{data}/cloud-maintenance/invocations/invocations.sqlite3?mode=ro',uri=True) as db:
                count=db.execute("SELECT count(*) FROM chats WHERE state='pending'").fetchone()[0]
            if count==1:break
            time.sleep(.02)
        assert count==1,'Unprivileged publisher did not durably accept the datagram'
        assert target.read_bytes()==raw,'Held admission changed the registry'
        finish_managed_children(controller,publisher,None,None,None)
        assert controller.process.returncode==publisher.process.returncode==0
        assert not list((data/'cloud-maintenance').rglob('controller.sock'))
        unprivileged("from cloud_maintenance_gate import MaintenanceGate; from invocation_queue import InvocationQueue; import sys; g=MaintenanceGate('/data/cloud-maintenance/gate',sys.argv[1]); s=g.status(); assert s['phase']=='held' and s['active']==s['unknown']==0; g.close(); q=InvocationQueue('/data/cloud-maintenance/invocations',sys.argv[1]); assert q.counts()=={'pending':1}; q.close()",account)
        # With the publisher stopped, verify real UID permissions permit atomic
        # alias replacement in the migrated directory without broadening /data.
        unprivileged("from invocation_registry import load_registry; from slack_signal import WatchRegistry; import sys; r=WatchRegistry({},load_registry('/data/store/invocation-registry',sys.argv[1])); assert r.register('1@s.whatsapp.net')=='AUTO_EXISTING'; assert r.register('3@s.whatsapp.net').startswith('AUTO_')",account)
        assert json.loads(target.read_text())['AUTO_EXISTING']=='1@s.whatsapp.net'
        assert legacy.read_bytes()==raw and data.stat().st_mode&0o777==original_mode
        assert target.stat().st_uid==UID and target.stat().st_mode&0o777==0o600
        print(account+': real runtime UID, held queue, migrated registry and shutdown PASS')
    finally:
        event.close()
        for child in (publisher,controller):
            if child is not None and child.process.poll() is None:child.stop(timeout=2)


if __name__=='__main__':main()
