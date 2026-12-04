"""Real pinned tunnel runtime + real Go MCP, loopback synthetic fixtures only.

No hosted OpenAI control plane, HA connection, or WhatsApp access is used.
The Go driver verifies exactly one normal and one lost-response fake send per account.
"""
import http.client
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit


class Client:
    def __init__(self, url, token=None, ca=None):
        self.url = urlsplit(url)
        self.headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}
        if token:
            self.headers['Authorization'] = 'Bearer ' + token
        self.context = ssl.create_default_context(cadata=ca) if ca else None
        self.counter = 0

    def rpc(self, method, params=None, notification=False):
        self.counter += 1
        payload = dict(jsonrpc='2.0', method=method, params=params or {})
        if not notification:
            payload['id'] = self.counter
        if self.url.scheme == 'https':
            conn = http.client.HTTPSConnection(self.url.hostname, self.url.port, context=self.context, timeout=15)
        else:
            assert self.url.hostname == '127.0.0.1', 'Only loopback fixture ingress allowed'
            conn = http.client.HTTPConnection(self.url.hostname, self.url.port, timeout=15)
        try:
            conn.request('POST', self.url.path, json.dumps(payload), self.headers)
            response = conn.getresponse()
            body = response.read()
            assert response.status < 400, 'MCP fixture request rejected: ' + str(response.status)
            if response.getheader('Mcp-Session-Id'):
                self.headers['Mcp-Session-Id'] = response.getheader('Mcp-Session-Id')
            if not body:
                return None
            if response.getheader('Content-Type', '').startswith('text/event-stream'):
                events = [json.loads(line[5:].strip()) for line in body.splitlines() if line.startswith(b'data:')]
                return next(event for event in events if event.get('id') == self.counter)
            return json.loads(body)
        finally:
            conn.close()

    def initialize(self):
        result = self.rpc('initialize', {'protocolVersion':'2025-03-26', 'capabilities':{},
            'clientInfo':{'name':'synthetic-direct-acceptance', 'version':'1'}})
        assert 'result' in result, result
        self.headers['MCP-Protocol-Version'] = result['result']['protocolVersion']
        self.rpc('notifications/initialized', notification=True)


fixtures = json.load(sys.stdin)
binary = os.environ['CLOUD_TEST_TUNNEL_BINARY']
with tempfile.TemporaryDirectory(prefix='direct-transport-fixtures-') as directory:
    root = Path(directory)
    for account, fixture in fixtures.items():
        ca = root / (account + '.pem')
        ca.write_text(fixture['ca_pem'])
        ca.chmod(0o600)
        info = root / (account + '.json')
        # Do not inherit real tunnel credentials, config profiles or proxy vars.
        env = {'PATH':os.defpath, 'HOME':directory, 'CA_BUNDLE':str(ca),
               'MCP_EXTRA_HEADERS':'Authorization: env:FIXTURE_AUTHORIZATION',
               'FIXTURE_AUTHORIZATION':'Bearer ' + fixture['token'],
               'MCP_OAUTH_DISCOVERY':'disabled'}
        untrusted_env = dict(env)
        untrusted_env.pop('CA_BUNDLE')
        untrusted_info = root / (account + '-untrusted.json')
        with (root / (account + '-untrusted.log')).open('w+') as log:
            untrusted = subprocess.Popen([binary,'dev','proxy','--backend','go',
                '--mcp-server-url',fixture['url'],'--readiness-timeout','2s',
                '--url-file',str(untrusted_info),'--response-timeout','3s',
                '--listen','127.0.0.1:0','--duration','10s'], env=untrusted_env,
                stdout=log,stderr=log)
            try:
                deadline = time.monotonic() + 4
                while not untrusted_info.exists() and untrusted.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.05)
                # Local control-plane readiness does not establish backend TLS
                # connectivity. Explicitly attempt an MCP initialization.
                assert untrusted_info.exists(), 'Untrusted fixture ingress did not start'
                failed = Client(json.loads(untrusted_info.read_text())['mcp_url'])
                try:
                    failed.initialize()
                except (AssertionError, http.client.HTTPException, OSError):
                    pass
                else:
                    raise AssertionError('Untrusted backend certificate accepted')
                log.flush()
                log.seek(0)
                assert 'x509' in log.read().lower(), 'Missing certificate rejection evidence'
            finally:
                untrusted.terminate()
                try:
                    untrusted.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    untrusted.kill()
                    untrusted.wait()
        with (root / (account + '.log')).open('w+') as log:
            process = subprocess.Popen([binary, 'dev', 'proxy', '--backend', 'go',
                '--mcp-server-url', fixture['url'], '--url-file', str(info),
                '--listen', '127.0.0.1:0', '--duration', '60s'], env=env,
                stdout=log, stderr=log)
            try:
                deadline = time.monotonic() + 20
                while not info.exists() and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.05)
                assert info.exists(), 'Local tunnel fixture failed readiness (logs retained only during this test)'
                ingress = json.loads(info.read_text())['mcp_url']
                direct = Client(fixture['url'], fixture['token'], fixture['ca_pem'])
                tunnel = Client(ingress)
                direct.initialize()
                tunnel.initialize()
                baseline = direct.rpc('tools/list')['result']
                discovered = tunnel.rpc('tools/list')['result']
                assert discovered == baseline, 'Tunnel changed tool schemas/annotations/descriptions'
                names = {tool['name'] for tool in discovered['tools']}
                assert {'send_message','send_media','send_poll','forward_message'} <= names
                args = {'name':'list_messages','arguments':{'chat_jid':fixture['jid'],'limit':10}}
                assert tunnel.rpc('tools/call',args)['result'] == direct.rpc('tools/call',args)['result']
                sent = tunnel.rpc('tools/call', {'name':'send_message','arguments':{
                    'recipient':fixture['jid'],'text':'synthetic direct ' + account}})['result']
                assert not sent.get('isError') and sent['structuredContent']['id'] == 'OUT1', sent
                denied = tunnel.rpc('tools/call', {'name':'send_message','arguments':{
                    'recipient':'31600000099@s.whatsapp.net','text':'must not send'}})['result']
                assert denied['isError'], 'Upstream recipient restriction lost'
                unknown = tunnel.rpc('tools/call', {'name':'unknown_fixture_tool','arguments':{}})
                assert 'error' in unknown or unknown.get('result',{}).get('isError'), unknown
                # The official runtime allows forwarded Authorization to override
                # the static header. Another account's token must fail here, not
                # select a different endpoint or reuse the authenticated session.
                other = fixtures['b' if account == 'a' else 'a']
                tunnel.headers['Authorization'] = 'Bearer ' + other['token']
                try:
                    rejected = tunnel.rpc('tools/list')
                except AssertionError as error:
                    assert str(error) == 'MCP fixture request rejected: 401', str(error)
                else:
                    assert 'error' in rejected, 'Cross-account bearer was accepted'
                finally:
                    tunnel.headers.pop('Authorization')
                assert tunnel.rpc('tools/list')['result'] == baseline
                try:
                    uncertain = tunnel.rpc('tools/call', {'name':'send_message','arguments':{
                        'recipient':fixture['jid'],'text':'synthetic lost response ' + account}})
                except (AssertionError, http.client.HTTPException, OSError):
                    pass
                else:
                    assert 'error' in uncertain or uncertain.get('result',{}).get('isError'), 'Lost response falsely reported success'
                # A later independent request must work. Never retry the uncertain
                # send. Go verifies that the runtime itself dispatched it once.
                assert tunnel.rpc('tools/list')['result'] == baseline
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
print('A/B direct tunnel: catalog/read preservation, fake send, recipient/unknown-tool/cross-account denial, untrusted TLS rejection and no duplicate after lost write response passed.')
