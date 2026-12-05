"""One-time operator setup: private desktop OAuth grant for app-created files."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen
import webbrowser

SCOPE = 'https://www.googleapis.com/auth/drive.file'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('desktop_client', type=Path)
    parser.add_argument('private_output', type=Path)
    args = parser.parse_args()
    if args.private_output.exists():
        parser.error('Choose a new private output path')
    client = json.loads(args.desktop_client.read_text())['installed']
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    code = None

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            nonlocal code
            parsed = urlsplit(self.path)
            params = parse_qs(parsed.query)
            if parsed.path != '/callback' or params.get('state') != [state]:
                self.send_error(400)
                return
            code = params.get('code', [''])[0]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'Authorization response received. You may close this tab.')

    with HTTPServer(('127.0.0.1', 0), Callback) as server:
        redirect = f'http://127.0.0.1:{server.server_port}/callback'
        query = urlencode(dict(client_id=client['client_id'], redirect_uri=redirect,
                               response_type='code', scope=SCOPE, access_type='offline',
                               prompt='consent', state=state, code_challenge=challenge,
                               code_challenge_method='S256'))
        webbrowser.open('https://accounts.google.com/o/oauth2/v2/auth?' + query)
        deadline = time.monotonic() + 300
        while code is None and time.monotonic() < deadline:
            server.timeout = max(0.1, deadline - time.monotonic())
            server.handle_request()
    if not code:
        raise SystemExit('Google authorization was declined or timed out')
    credentials = {key: client[key] for key in ('client_id', 'client_secret')}
    body = urlencode(dict(credentials, code=code, redirect_uri=redirect,
                          grant_type='authorization_code', code_verifier=verifier)).encode()
    with urlopen(Request('https://oauth2.googleapis.com/token', data=body), timeout=30) as response:
        credentials['refresh_token'] = json.load(response)['refresh_token']
    fd = os.open(args.private_output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'w') as target:
        json.dump(credentials, target)


if __name__ == '__main__':
    main()
