"""Full synthetic HTTP -> private staging -> real worker -> cleanup check."""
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


def check_acquisition(archive, password, bindings):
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
        with tempfile.TemporaryDirectory(prefix='backup-acquire-') as stage:
            root=Path(stage).resolve();root.chmod(0o700)
            with patch('http.client.HTTPConnection',side_effect=local):
                result=acquire_backup_review('x'*32,'fixture',bindings,directory=root,location=None,
                    created_after=0,created_before=253402300799,password=password)
            assert result['archive_sha256']==hashlib.sha256(payload).hexdigest()
            assert result['archive_bytes']==len(payload)
            assert result['authenticated_encryption_verified'] is True
            assert result['temporary_copy_removed'] is True
            assert all(result[k] is False for k in ('source_authenticated','recovery_verified','execution_authorized','plaintext_written'))
            assert sorted(p.name for p in root.iterdir())==['.backup-review.lock']
            assert password not in json.dumps(result) and str(root) not in json.dumps(result)
        assert not root.exists()
        assert calls==['/backups/fixture/info']*2+['/backups/fixture/download?location=.local']+['/backups/fixture/info']*2
    finally:
        server.shutdown();server.server_close();thread.join()
    print('Synthetic backup acquisition: HTTP metadata/download, real bounded worker, metadata recheck and private-copy cleanup PASS')
