import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from supervisor_backup_download import SupervisorBackupDownloadTransport, BackupDownloadError


class BackupDownloadTests(unittest.TestCase):
    def setUp(self):
        self.mode='ok';self.calls=[];self.origins=[];self.data=b'synthetic backup bytes'*5000
        outer=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                outer.calls.append((self.path,self.headers.get('Authorization'),self.headers.get('Range')))
                try:
                    if outer.mode=='headers':time.sleep(.4)
                    self.send_response(302 if outer.mode=='redirect' else 206 if outer.mode=='range' else 200)
                    if outer.mode=='redirect':self.send_header('Location','http://foreign/secret')
                    self.send_header('Content-Type','application/json' if outer.mode=='json' else 'application/tar')
                    if outer.mode=='duplicate_type':self.send_header('Content-Type','application/tar')
                    if outer.mode!='missing_length':self.send_header('Content-Length',str(len(outer.data)+(1 if outer.mode=='size' else 0)))
                    if outer.mode=='duplicate_length':self.send_header('Content-Length',str(len(outer.data)))
                    if outer.mode=='transfer':self.send_header('Transfer-Encoding','chunked')
                    if outer.mode=='encoding':self.send_header('Content-Encoding','gzip')
                    if outer.mode=='content_range':self.send_header('Content-Range','bytes 0-1/100')
                    self.end_headers()
                    if outer.mode=='drip':
                        for _ in range(20):
                            self.wfile.write(b'x');self.wfile.flush();time.sleep(.04)
                    else:self.wfile.write(outer.data[:5] if outer.mode=='truncated' else outer.data)
                except (BrokenPipeError,ConnectionResetError):pass
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);self.server.daemon_threads=True
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.stop)
        real=http.client.HTTPConnection
        def local(host,port,**kwargs):
            self.origins.append((host,port))
            return real('127.0.0.1',self.server.server_port,**kwargs)
        mocked=patch('supervisor_backup_download.http.client.HTTPConnection',side_effect=local)
        mocked.start();self.addCleanup(mocked.stop)
    def stop(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
    def transport(self,**kwargs):
        options=dict(location=None,expected_size=len(self.data),timeout=.15);options.update(kwargs)
        return SupervisorBackupDownloadTransport('synthetic-token-'+'x'*32,'fixture',**options)
    def test_exact_copy_stream_size_hash_and_no_authority(self):
        for location,expected in ((None,'.local'),('.local','.local'),('fixture_mount','fixture_mount')):
            sink=io.BytesIO()
            result=self.transport(location=location).download_to(sink)
            self.assertEqual(sink.getvalue(),self.data)
            self.assertEqual(result['archive_sha256'],hashlib.sha256(self.data).hexdigest())
            self.assertEqual(result['archive_bytes'],len(self.data))
            self.assertTrue(all(result[k] is False for k in ('source_authenticated','archive_integrity_verified','recovery_verified','execution_authorized')))
            self.assertEqual(self.calls[-1],('/backups/fixture/download?location='+expected,'Bearer synthetic-token-'+'x'*32,None))
        self.assertEqual(self.origins,[('172.30.32.2',80)]*3)
    def test_malformed_headers_never_write_or_retry(self):
        for mode in ('redirect','range','json','duplicate_type','size','missing_length','duplicate_length','transfer','encoding','content_range'):
            self.mode=mode;sink=io.BytesIO();before=len(self.calls)
            with self.subTest(mode=mode),self.assertRaises(BackupDownloadError) as error:
                self.transport().download_to(sink)
            self.assertEqual(str(error.exception),'Bound backup download unavailable or inconsistent')
            self.assertEqual(sink.getvalue(),b'');self.assertEqual(len(self.calls),before+1)
    def test_truncation_and_deadlines(self):
        for mode in ('truncated','headers','drip'):
            self.mode=mode;started=time.monotonic()
            with self.subTest(mode=mode),self.assertRaises(BackupDownloadError):self.transport().download_to(io.BytesIO())
            self.assertLess(time.monotonic()-started,.6)
    def test_cancellation_before_connect_and_during_waiting_headers(self):
        stop=threading.Event();stop.set()
        with self.assertRaises(BackupDownloadError):self.transport().download_to(io.BytesIO(),stop=stop)
        self.assertFalse(self.origins)
        stop.clear();self.mode='headers'
        timer=threading.Timer(.05,stop.set);timer.start()
        started=time.monotonic()
        try:
            with self.assertRaises(BackupDownloadError):self.transport(timeout=5).download_to(io.BytesIO(),stop=stop)
            self.assertLess(time.monotonic()-started,.35)
        finally:timer.cancel();timer.join()

    def test_invalid_bindings_do_not_connect(self):
        for options in ({'location':'.cloud_backup'},{'location':'../bad'},{'expected_size':True},{'expected_size':2_000_000_001},{'timeout':float('nan')}):
            with self.assertRaises(BackupDownloadError):self.transport(**options)
        self.assertEqual(self.origins,[])
    def test_sink_failure_is_generic_and_not_retried(self):
        class Sink:
            def write(self,data):raise OSError('private storage detail')
        with self.assertRaises(BackupDownloadError) as error:self.transport().download_to(Sink())
        self.assertNotIn('private',str(error.exception));self.assertEqual(len(self.calls),1)
        class ShortSink:
            def write(self,data):return len(data)-1
        with self.assertRaises(BackupDownloadError):self.transport().download_to(ShortSink())


if __name__=='__main__':unittest.main()
