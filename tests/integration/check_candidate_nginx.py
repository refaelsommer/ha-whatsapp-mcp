"""Run only inside a fresh candidate image: synthetic loopback TLS proxy test.

Uses the generated entrypoint's actual Nginx template, not a second approximation.
No HA options, WhatsApp process or external network connection is used.
"""
import ast
import base64
import hashlib
import http.client
import http.server
import json
from pathlib import Path
import ssl
import subprocess
import tempfile
import threading
import time

from cloud_provision import cloud_nginx_location


class Fixture(http.server.BaseHTTPRequestHandler):
    aborted = threading.Event()
    partial_received = threading.Event()
    def do_POST(self):
        expected = {'/mcp': 'legacy-fixture-' + 'l' * 32,
                    '/cloud/mcp': 'cloud-fixture-' + 'c' * 32}.get(self.path)
        if not expected or self.headers.get('Authorization') != 'Bearer ' + expected:
            self.send_error(401)
            return
        assert self.headers.get('Host') == '127.0.0.1:8080'
        length = int(self.headers.get('Content-Length', 0))
        if self.headers.get('X-Fixture-Interrupt') == 'yes':
            # Establish actual streaming before the client disconnects. Closing
            # immediately after send races Nginx accepting/forwarding the request.
            prefix = self.rfile.read(min(65536, length))
            if len(prefix) == 65536: self.partial_received.set()
            body = prefix + self.rfile.read(length - len(prefix))
        else:
            body = self.rfile.read(length)
        if len(body) != int(self.headers.get('Content-Length', 0)):
            self.aborted.set()
            return
        if body == b'{"fixture":"cloud-proxy"}':
            result = json.dumps({'path': self.path, 'fixture': 'ok'}).encode()
        else:
            args = json.loads(body)['params']['arguments']
            payload = base64.b64decode(args['data_base64'], validate=True)
            assert len(payload) == 262144 and hashlib.sha256(payload).hexdigest() == args['sha256']
            result = json.dumps({'received': len(payload), 'sha256': args['sha256']}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(result)))
        self.end_headers()
        self.wfile.write(result)

    def log_message(self, *_):
        pass


tree = ast.parse(Path('/run.py').read_text())
templates = [node.args[0] for node in ast.walk(tree)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
             and node.func.attr == 'write_text' and isinstance(node.func.value, ast.Name)
             and node.func.value.id == 'conf']
assert len(templates) == 1, 'Nginx template changed; review the integration test'
backend = http.server.ThreadingHTTPServer(('127.0.0.1', 8080), Fixture)
thread = threading.Thread(target=backend.serve_forever, daemon=True)
thread.start()
try:
    with tempfile.TemporaryDirectory(prefix='candidate-nginx-') as directory:
        root = Path(directory)
        cert, key = root / 'cert.pem', root / 'key.pem'
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                        '-keyout', str(key), '-out', str(cert), '-subj', '/CN=127.0.0.1',
                        '-addext', 'subjectAltName=IP:127.0.0.1'], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        context = ssl.create_default_context(cafile=str(cert))

        chunk = bytes(range(256)) * 1024
        chunk_hash = hashlib.sha256(chunk).hexdigest()
        chunk_request = json.dumps({'jsonrpc':'2.0', 'id':1, 'method':'tools/call',
            'params':{'name':'media_upload_chunk','arguments':{'job':'synthetic_proxy_fixture',
            'offset':0,'data_base64':base64.b64encode(chunk).decode(),'sha256':chunk_hash}}}).encode()
        root.chmod(0o755)
        temporary_paths = [root/'client-body', root/'proxy-body']
        for temporary in temporary_paths:
            temporary.mkdir(); temporary.chmod(0o777)

        def no_payload_files():
            deadline = time.monotonic() + 5
            while any(p.is_file() for d in temporary_paths for p in d.rglob('*')):
                assert time.monotonic() < deadline, 'Proxy retained a temporary payload file'
                time.sleep(0.01)

        def request(path, token, payload=b'{"fixture":"cloud-proxy"}', length=None):
            conn = http.client.HTTPSConnection('127.0.0.1', 8443, context=context, timeout=5)
            try:
                headers = {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token}
                if length is not None: headers['Content-Length'] = str(length)
                conn.request('POST', path, payload, headers)
                response = conn.getresponse()
                return response.status, response.read()
            finally:
                conn.close()

        for enabled in (False, True):
            config = eval(compile(ast.Expression(templates[0]), '<candidate-nginx>', 'eval'),
                          {'__builtins__': {}, 'cloud_nginx_location': cloud_nginx_location, 'cloud_ready': enabled})
            config = config.replace('/data/tls-cert.pem', str(cert)).replace('/data/tls-key.pem', str(key))
            config = config.replace('/tmp/mcp-nginx.pid', str(root / 'nginx.pid'))
            config = config.replace('http {', 'http {\n    client_body_temp_path ' + str(temporary_paths[0]) + ';\n    proxy_temp_path ' + str(temporary_paths[1]) + ';')
            path = root / 'nginx.conf'
            path.write_text(config)
            subprocess.run(['nginx', '-t', '-c', str(path)], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with (root / 'nginx.log').open('w') as log:
                proxy = subprocess.Popen(['nginx', '-g', 'daemon off;', '-c', str(path)], stdout=log, stderr=log)
                try:
                    deadline = time.monotonic() + 5
                    while True:
                        try:
                            status, _ = request('/mcp', 'legacy-fixture-' + 'l' * 32)
                            break
                        except OSError:
                            if proxy.poll() is not None or time.monotonic() >= deadline:
                                raise AssertionError('Candidate TLS proxy failed readiness')
                            time.sleep(0.05)
                    assert status == 200, 'Legacy TLS route changed'
                    status, body = request('/cloud/mcp', 'cloud-fixture-' + 'c' * 32)
                    assert status == (200 if enabled else 404), 'Cloud route activation mismatch'
                    if enabled:
                        assert json.loads(body) == {'path': '/cloud/mcp', 'fixture': 'ok'}
                        assert request('/cloud/mcp', 'legacy-fixture-' + 'l' * 32)[0] == 401
                        assert request('/cloud/mcp', '')[0] == 401
                        status, transferred = request('/cloud/mcp', 'cloud-fixture-' + 'c' * 32, chunk_request)
                        assert status == 200 and json.loads(transferred) == {'received':262144,'sha256':chunk_hash}
                        no_payload_files()
                        # Reject an oversized declaration before accepting its body.
                        assert request('/cloud/mcp', 'cloud-fixture-' + 'c' * 32, b'', 1048577)[0] == 413
                        Fixture.aborted.clear()
                        Fixture.partial_received.clear()
                        interrupted = http.client.HTTPSConnection('127.0.0.1',8443,context=context,timeout=5)
                        interrupted.putrequest('POST','/cloud/mcp')
                        interrupted.putheader('Authorization','Bearer cloud-fixture-' + 'c' * 32)
                        interrupted.putheader('Content-Type','application/json')
                        interrupted.putheader('X-Fixture-Interrupt','yes')
                        interrupted.putheader('Content-Length',str(len(chunk_request)))
                        try:
                            interrupted.endheaders()
                            interrupted.send(chunk_request[:131072])
                            assert Fixture.partial_received.wait(5), 'Partial body was not streamed before disconnect'
                        finally:
                            interrupted.close()
                        assert Fixture.aborted.wait(5), 'Interrupted body did not reach streaming backend'
                        no_payload_files()
                    assert request('/mcp', 'cloud-fixture-' + 'c' * 32)[0] == 401
                    assert request('/unknown', 'cloud-fixture-' + 'c' * 32)[0] == 404
                finally:
                    proxy.terminate()
                    try:
                        proxy.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proxy.kill()
                        proxy.wait()
finally:
    backend.shutdown()
    backend.server_close()
    thread.join(timeout=5)
print('Candidate Nginx TLS: routing, credentials, 256 KiB media chunk integrity, oversized-body rejection and interrupted-upload temp cleanup passed.')
