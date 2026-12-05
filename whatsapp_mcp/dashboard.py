"""Supervisor ingress dashboard for the single-app pairing candidate."""
import hmac
import secrets
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs
from http.client import HTTPException
from worker_http import WorkerConnection

from concurrent.futures import ThreadPoolExecutor
from accounts import SLOTS


def account_health(ref, worker):
    if not worker or worker.process.poll() is not None:
        return 'Worker starting'
    conn = WorkerConnection(ref, timeout=2)
    try:
        conn.request('GET', '/healthz', headers={'Authorization': 'Bearer ' + worker.token})
        with conn.getresponse() as response:
            if response.status == 503:
                return 'Signed out'
            if response.status != 200:
                return 'Health check unavailable'
            state = response.read(32).strip()
            return {b'ok': 'Logged in', b'pairing': 'Awaiting QR scan'}.get(state, 'Unknown session state')
    except (OSError, HTTPException):
        return 'Worker starting'
    finally:
        conn.close()



class Dashboard(ThreadingHTTPServer):
    def __init__(self, address, accounts, workers):
        self.accounts = accounts
        self.workers = workers
        self.form_token = secrets.token_urlsafe(32)
        super().__init__(address, Handler)

    def verify_request(self, request, address):
        return address[0] == '172.30.32.2'


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, data, mime='text/html; charset=utf-8'):
        if isinstance(data, str):
            data = data.encode()
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'none'; form-action 'self'; img-src 'self'; style-src 'unsafe-inline'; base-uri 'none'")
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(data)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = self.path.partition('?')[0]
        if path == '/':
            accounts = self.server.accounts.list()
            with ThreadPoolExecutor(max_workers=10) as pool:
                statuses = dict(zip((ref for ref, _ in accounts),
                                    pool.map(account_health, (ref for ref, _ in accounts),
                                             (self.server.workers.running.get(ref) for ref, _ in accounts))))
            rows = []
            for ref, name in accounts:
                rows.append(f'<article><h2>{escape(name)}</h2><p>{ref} · {statuses[ref]}</p>'
                            f'<a href="setup/{ref}">View account</a></article>')
            form = ''
            used = {ref for ref, _ in accounts}
            available = SLOTS[2:] if self.server.accounts.reserve_legacy else SLOTS
            if any(ref not in used for ref in available):
                form = f'''<form method="post" action="accounts"><label>Account name
<input name="name" required maxlength="64"></label><input type="hidden" name="token" value="{self.server.form_token}">
<input type="hidden" name="request" value="{secrets.token_hex(16)}"><button>＋ Add account</button></form>'''
            return self.reply(200, f'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>WhatsApp accounts</title>
<style>*{{box-sizing:border-box}}body{{background:#f4f7f5;color:#17392f;font:16px system-ui;margin:0}}
main{{max-width:760px;margin:auto;padding:clamp(16px,5vw,48px)}}article,form{{background:white;border:1px solid #cbdad3;padding:18px;border-radius:12px;margin:12px 0}}
h1,h2{{margin:.3em 0}}label,input{{display:block}}input,button{{padding:10px;border:1px solid #93aa9e;border-radius:6px;margin-top:8px;font:inherit;max-width:100%}}
button{{background:#12523d;color:white}}a{{color:#12523d}}</style><main><h1>WhatsApp accounts</h1>
<p>Dashboard running · {self.server.tunnel.status() if self.server.tunnel else "Shared tunnel disabled"} · {len(accounts)} of 10 account slots used</p>{''.join(rows)}{form}</main></html>''')
        if path.startswith('/setup/'):
            ref = path.removeprefix('/setup/')
            name = dict(self.server.accounts.list()).get(ref)
            if ref not in SLOTS or name is None:
                return self.reply(404, 'Unknown account')
            state = account_health(ref, self.server.workers.running.get(ref))
            refresh = '<meta http-equiv="refresh" content="5">'
            if state == 'Logged in':
                refresh = ''
                content = '<p>This account is linked.</p>'
            elif state == 'Awaiting QR scan':
                content = (f'<p>On your phone, open WhatsApp → Linked devices → Link a device.</p>'
                           f'<img src="../pair/{ref}" alt="WhatsApp pairing QR code">')
            elif state == 'Signed out':
                content = '<p>WhatsApp has ended the pairing session.</p>'
            else:
                content = '<p>Waiting for WhatsApp. This page checks again automatically.</p>'
            return self.reply(200, f'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">{refresh}
<title>{escape(name)} · WhatsApp accounts</title><style>
body{{margin:0;background:#f4f7f5;color:#17392f;font:16px system-ui}}
main{{max-width:540px;margin:auto;padding:24px}}img{{display:block;width:100%;max-width:360px;height:auto}}
a{{color:#12523d}}</style><main><a href="../">All accounts</a>
<h1>{escape(name)}</h1><p>{state}</p>{content}</main></html>''')
        prefix = '/pair/'
        ref = path[len(prefix):] if path.startswith(prefix) else None
        if ref not in SLOTS or ref not in dict(self.server.accounts.list()):
            return self.reply(404, 'Unknown account')
        worker = self.server.workers.running.get(ref)
        if not worker or worker.process.poll() is not None:
            return self.reply(503, 'Worker starting. Refresh in a moment.')
        conn = WorkerConnection(ref, timeout=3)
        try:
            conn.request('GET', '/pair', headers={'Authorization': 'Bearer ' + worker.token})
            with conn.getresponse() as response:
                if response.status != 200:
                    return self.reply(503, 'Pairing QR unavailable. Return to accounts or refresh.')
                payload = response.read(512 * 1024 + 1)
                if response.headers.get_content_type() != 'image/png' or len(payload) > 512 * 1024:
                    return self.reply(502, 'Unexpected pairing response')
                return self.reply(200, payload, 'image/png')
        except (OSError, HTTPException):
            return self.reply(503, 'Pairing service starting. Refresh in a moment.')
        finally:
            conn.close()

    def do_POST(self):
        if self.path != '/accounts':
            return self.reply(404, 'Unknown operation')
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 2048 or self.headers.get_content_type() != 'application/x-www-form-urlencoded':
                return self.reply(400, 'Invalid account form')
            form = parse_qs(self.rfile.read(size).decode(), strict_parsing=True, max_num_fields=3)
            if not hmac.compare_digest(form['token'][0].encode(), self.server.form_token.encode()):
                return self.reply(403, 'Reload the dashboard and try again')
            ref = self.server.accounts.add(form['name'][0], form['request'][0])
        except (KeyError, ValueError):
            return self.reply(400, 'Unable to add account. Reload and check available slots.')
        self.send_response(303)
        self.send_header('Location', 'setup/' + ref)
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
