import json
import os
from pathlib import Path
import socketserver
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from cloud_artifact_check import COMPONENTS
from cloud_docker_inspection import DockerInspectionTransport, DockerInspectionError


class InspectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name).resolve() / 'engine.sock')
        self.bindings = {role: dict(container_id=str(i)*64, image_id='sha256:'+str(i+3)*64)
                         for i, role in enumerate(COMPONENTS, 1)}
        self.calls = []; self.mode = 'ok'
        outer = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self):
                outer.calls.append((self.command, self.path, dict(self.headers)))
                try:
                    if outer.mode == 'delay': time.sleep(.3)
                    identifier = self.path.split('/')[-2]
                    body = json.dumps({'Id': identifier, 'private': 'fixture-private'}).encode()
                    if outer.mode == 'foreign': body = b'{"Id":"foreign"}'
                    if outer.mode == 'duplicate': body = ('{"Id":"'+identifier+'","Id":"'+identifier+'"}').encode()
                    if outer.mode == 'large': body = b'x'*(1024*1024+1)
                    self.send_response(404 if outer.mode == 'removed' else 302 if outer.mode == 'redirect' else 200)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(body)+(10 if outer.mode=='truncated' else 0)))
                    if outer.mode == 'ambiguous': self.send_header('Transfer-Encoding', 'chunked')
                    self.end_headers(); self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError): pass
        class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
            daemon_threads = True
        self.server = Server(self.path, Handler)
        os.chmod(self.path, 0o600)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)
        self.transport = self.make()

    def stop(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()

    def make(self, **kw):
        return DockerInspectionTransport(self.path, self.bindings, owner_uid=os.getuid(),
                                         api_version='v1.47', timeout=kw.get('timeout', .1))

    def test_all_exact_reads_and_configuration_copy(self):
        for role, binding in self.bindings.items():
            self.assertEqual(json.loads(self.transport.inspect_container(role))['Id'], binding['container_id'])
            self.assertEqual(json.loads(self.transport.inspect_image(role))['Id'], binding['image_id'])
        self.assertEqual(len(self.calls), 6)
        for method, path, headers in self.calls:
            self.assertEqual(method, 'GET'); self.assertTrue(path.startswith('/v1.47/'))
            self.assertNotIn('Authorization', headers)
        role = COMPONENTS[0]
        self.bindings[role]['container_id'] = 'f'*64
        self.transport.inspect_container(role)
        self.assertNotIn('f'*64, self.calls[-1][1])

    def test_reject_foreign_role_without_io(self):
        for role in ('foreign', '../containers/json', '', None):
            with self.assertRaises(DockerInspectionError): self.transport.inspect_container(role)
        self.assertEqual(self.calls, [])

    def test_bad_responses_no_retry_and_private_error(self):
        for mode in ('foreign', 'duplicate', 'large', 'redirect', 'truncated', 'ambiguous', 'removed', 'delay'):
            self.mode = mode
            before = len(self.calls)
            with self.assertRaises(DockerInspectionError) as error:
                self.transport.inspect_container(COMPONENTS[0])
            self.assertEqual(len(self.calls), before+1)
            self.assertNotIn('fixture-private', str(error.exception))
            self.assertNotIn(self.path, str(error.exception))

    def test_changed_socket_permissions_rejected_before_io(self):
        os.chmod(self.path, 0o666)
        with self.assertRaises(DockerInspectionError): self.transport.inspect_container(COMPONENTS[0])
        with self.assertRaises(DockerInspectionError): self.make()
        self.assertEqual(self.calls, [])

    def test_configuration_rejected(self):
        for timeout in (True, 0, 31, float('nan')):
            with self.assertRaises(DockerInspectionError): self.make(timeout=timeout)
        alias = str(Path(self.temp.name).resolve() / 'alias')
        os.symlink(self.path, alias)
        with self.assertRaises(DockerInspectionError):
            DockerInspectionTransport(alias, self.bindings, owner_uid=os.getuid(), api_version='v1.47')
        self.bindings[COMPONENTS[0]]['container_id'] = '../../info'
        with self.assertRaises(DockerInspectionError): self.make()
        self.assertEqual(self.calls, [])
