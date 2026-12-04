"""Run only inside a fresh candidate image: synthetic loopback TLS proxy test.

Uses the generated entrypoint's actual Nginx template, not a second approximation.
No HA options, WhatsApp process or external network connection is used.
"""
import ast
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
    def do_POST(self):
        expected = {'/mcp': 'legacy-fixture-' + 'l' * 32,
                    '/cloud/mcp': 'cloud-fixture-' + 'c' * 32}.get(self.path)
        if not expected or self.headers.get('Authorization') != 'Bearer ' + expected:
            self.send_error(401)
            return
        assert self.headers.get('Host') == '127.0.0.1:8080'
        body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        assert body == b'{"fixture":"cloud-proxy"}'
        result = json.dumps({'path': self.path, 'fixture': 'ok'}).encode()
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

        def request(path, token):
            conn = http.client.HTTPSConnection('127.0.0.1', 8443, context=context, timeout=5)
            try:
                conn.request('POST', path, b'{"fixture":"cloud-proxy"}',
                             {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token})
                response = conn.getresponse()
                return response.status, response.read()
            finally:
                conn.close()

        for enabled in (False, True):
            config = eval(compile(ast.Expression(templates[0]), '<candidate-nginx>', 'eval'),
                          {'__builtins__': {}, 'cloud_nginx_location': cloud_nginx_location, 'cloud_ready': enabled})
            config = config.replace('/data/tls-cert.pem', str(cert)).replace('/data/tls-key.pem', str(key))
            config = config.replace('/tmp/mcp-nginx.pid', str(root / 'nginx.pid'))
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
print('Candidate Nginx TLS: disabled/enabled cloud routing, legacy preservation and credential forwarding passed.')
