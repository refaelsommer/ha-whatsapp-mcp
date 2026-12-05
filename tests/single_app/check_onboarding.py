"""Exercise the admin form and pairing page using disposable worker health."""
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from threading import Thread
from unittest.mock import patch
from urllib.parse import urlencode
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from accounts import Accounts
from dashboard import Dashboard


class TestDashboard(Dashboard):
    def verify_request(self, request, address):
        return address[0] == '127.0.0.1'


with tempfile.TemporaryDirectory() as tmp:
    registry = Accounts(Path(tmp), reserve_legacy=True)
    server = TestDashboard(('127.0.0.1', 0), registry, SimpleNamespace(running={}))
    server.tunnel = None
    thread = Thread(target=server.serve_forever)
    thread.start()
    def request(method, path, body=None):
        conn = HTTPConnection(*server.server_address, timeout=5)
        try:
            conn.request(method, path, body, {'Content-Type':'application/x-www-form-urlencoded'})
            with conn.getresponse() as response:
                return response.status, response.headers, response.read().decode()
        finally:
            conn.close()
    try:
        status, headers, page = request('GET', '/?first=open')
        assert status == 200 and 'Add account' in page and headers['Cache-Control'] == 'no-store'
        status, headers, body = request('HEAD', '/?first=open')
        assert status == 200 and int(headers['Content-Length']) > 0 and body == ''
        fields = dict(re.findall(r'type="hidden" name="([^"]+)" value="([^"]+)"', page))
        form = urlencode(dict(fields, name='Test & phone'))
        for _ in range(2):
            code, headers, _ = request('POST', '/accounts', form)
            assert code == 303 and headers['Location'] == 'setup/person-c'
        assert registry.list() == [('person-c', 'Test & phone')]
        for state in ('Worker starting', 'Awaiting QR scan', 'Logged in'):
            with patch('dashboard.account_health', return_value=state):
                code, headers, page = request('GET', '/setup/person-c?v=1')
                assert code == 200 and headers['Cache-Control'] == 'no-store'
                assert 'Test &amp; phone' in page
                assert ('../pair/person-c' in page) == (state == 'Awaiting QR scan')
                assert ('http-equiv="refresh"' in page) == (state != 'Logged in')
        assert request('GET', '/setup/person-a')[0] == 404
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
