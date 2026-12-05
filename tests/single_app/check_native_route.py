"""Test scoped MCP dispatch and peer ownership with real Linux TCP sockets."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from scoped_endpoint import configured_catalog


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        if self.path != '/cloud/mcp' or self.headers['Authorization'] != 'Bearer ' + 'a' * 48:
            self.send_error(403)
            return
        msg = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        result = {'tools': [{'name':'connection_status'}]} if msg['method'] == 'tools/list' else {}
        raw = json.dumps({'jsonrpc':'2.0','id':msg.get('id'),'result':result}).encode()
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
        print('request', flush=True)


if len(sys.argv) == 2:
    server = HTTPServer(('127.0.0.1', int(sys.argv[1])), Fixture)
    print('ready', flush=True)
    server.serve_forever()
else:
    for ref, port, correct in [('person-a', 18100, True), ('person-b', 18101, False)]:
        process = subprocess.Popen([sys.executable, __file__, str(port)], user=63000,
                                   group=63000, extra_groups=[], stdout=subprocess.PIPE, text=True)
        try:
            assert process.stdout.readline().strip() == 'ready'
            catalog = configured_catalog([{'ref':ref, 'tools':['connection_status']}],
                                         {ref:{'token':'a'*48}})
            if correct:
                assert catalog.list_tools()[0]['name'] == 'person_a__connection_status'
            else:
                try:
                    catalog.list_tools()
                except ConnectionError:
                    pass
                else:
                    raise AssertionError('Wrong-account listener accepted')
        finally:
            process.terminate()
            output, _ = process.communicate(timeout=5)
        assert output.splitlines() == (['request']*3 if correct else [])
