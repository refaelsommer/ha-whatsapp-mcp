"""Full synthetic HTTP -> private staging -> real worker -> cleanup check."""
from contextlib import ExitStack
import os
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
from unittest.mock import patch

sys.path.insert(0,'/verification/scripts')
from cloud_backup_acquisition import acquire_backup_review
from cloud_recovery_worker import collect_recovery_in_worker
from cloud_maintenance_gate import MaintenanceGate
from cloud_maintenance_status import MaintenanceStatusRPC,MaintenanceStatusSocket,MaintenanceStatusClient


def check_acquisition(archive, password, bindings,source_payload=None):
    payload=archive.read_bytes();calls=[]
    metadata=dict(slug='fixture',type='partial',compressed=True,date='2026-12-05T00:00:00Z',
        locations=[None],location_attributes={'.local':dict(protected=True,size_bytes=len(payload))},
        addons=list(bindings.values()))
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            calls.append(self.path)
            assert self.headers.get('Authorization')=='Bearer '+'x'*32
            if self.path=='/backups/fixture/info':
                body=json.dumps(dict(result='ok',data=metadata)).encode();kind='application/json'
            elif self.path=='/backups/fixture/download?location=.local':body=payload;kind='application/tar'
            else:raise AssertionError('Unexpected route')
            self.send_response(200);self.send_header('Content-Type',kind)
            self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    original=http.client.HTTPConnection
    def local(host,port,**kwargs):
        assert (host,port)==('172.30.32.2',80)
        return original('127.0.0.1',server.server_port,**kwargs)
    try:
        with tempfile.TemporaryDirectory(prefix='backup-source-') as sources, ExitStack() as owners, tempfile.TemporaryDirectory(prefix='backup-acquire-') as stage:
            source_bindings={};source_calls=[]
            if source_payload is not None:
                for role in bindings:
                    source=Path(sources).resolve()/role;source.mkdir(mode=0o700)
                    data=source/'data';data.mkdir(mode=0o700)
                    fixture=data/'fixture.bin';fixture.write_bytes(source_payload);fixture.chmod(0o600)
                    gate=MaintenanceGate(source/'gate',role,initialize=True);owners.callback(gate.close)
                    service=MaintenanceStatusSocket(source/'status.sock',MaintenanceStatusRPC(gate,'t'*32),client_uid=os.getuid())
                    owners.callback(service.close);service.start()
                    client=MaintenanceStatusClient(source/'status.sock',role,'t'*32,owner_uid=os.getuid())
                    source_bindings[role]=(data,client.status()['cycle_fingerprint'],dict(path=str(source/'status.sock'),token='t'*32,owner_uid=os.getuid()))
            def collect_sources():
                required={}
                for role,(data,cycle,binding) in source_bindings.items():
                    source_calls.append(role)
                    value=collect_recovery_in_worker(data,role,{'fixture.bin':dict(owner=os.getuid(),optional=False)},
                        binding,cycle,root_owner=os.getuid(),wall_seconds=10)
                    required[role]=value['required_files']
                return required
            root=Path(stage).resolve();root.chmod(0o700)
            with patch('http.client.HTTPConnection',side_effect=local):
                result=acquire_backup_review('x'*32,'fixture',bindings,directory=root,location=None,
                    created_after=0,created_before=253402300799,password=password,
                    source_manifest=collect_sources if source_payload is not None else None)
            assert result['archive_sha256']==hashlib.sha256(payload).hexdigest()
            assert result['archive_bytes']==len(payload)
            assert result['authenticated_encryption_verified'] is True
            assert result['temporary_copy_removed'] is True
            assert result['source_content_stable'] is (source_payload is not None)
            if source_payload is not None:assert source_calls==list(bindings)*2
            assert all(result[k] is False for k in ('source_authenticated','recovery_verified','execution_authorized','plaintext_written'))
            assert sorted(p.name for p in root.iterdir())==['.backup-review.lock']
            assert password not in json.dumps(result) and str(root) not in json.dumps(result)
        assert not root.exists()
        assert calls==['/backups/fixture/info']*2+['/backups/fixture/download?location=.local']+['/backups/fixture/info']*2
    finally:
        server.shutdown();server.server_close();thread.join()
    print('Synthetic backup acquisition with optional real held-source workers: HTTP metadata/download, real bounded worker, metadata recheck and private-copy cleanup PASS')
