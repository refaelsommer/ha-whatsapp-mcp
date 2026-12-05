"""Supervisor-only account status page; no message or identity data."""
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from time import monotonic

from upstream import AccountHealthTransport, UpstreamError


def account_card(options, account):
    prefix = 'person_' + account + '_'
    status = 'Health probe unconfigured'
    detail = 'Configure an account-specific HTTPS health connection.'
    for role in ('health', 'file', 'read', 'write'):
        values = [options.get(prefix + role + '_' + field) for field in
                  ('upstream_url', 'token', 'ca_pem')]
        if all(values):
            try:
                seen = AccountHealthTransport(*values, timeout=3).connection_status()
                status = ('Pairing' if seen['pairing'] else 'Signed out' if not seen['logged_in']
                          else 'Connected' if seen['connected'] else 'Disconnected')
                detail = 'WhatsApp session checked via the account server.'
            except UpstreamError:
                status, detail = 'Unavailable', 'Account status request failed.'
            break
    mode = 'Direct' if options.get(prefix + 'route_mode') == 'direct' else 'Pilot'
    return (f'<article><small>WHATSAPP ACCOUNT</small><h2>Person {account.upper()}</h2>'
            f'<strong>{status}</strong><p>{detail}</p><footer>{mode} route configured</footer></article>')


class Dashboard(ThreadingHTTPServer):
    def verify_request(self, request, client_address):
        return client_address[0] == '172.30.32.2'


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path != '/':
            self.send_error(404)
            return
        cards = ''.join(account_card(self.server.options, key) for key in ('a', 'b'))
        stamp = datetime.now(timezone.utc).strftime('%H:%M:%S UTC')
        minutes = int((monotonic() - self.server.started) / 60)
        body = f'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>WhatsApp connections</title>
<style>*{{box-sizing:border-box}}body{{font:16px system-ui;background:#eef4f1;color:#153c32;margin:0}}
main{{max-width:960px;margin:auto;padding:clamp(18px,5vw,60px)}}h1{{font-size:clamp(28px,5vw,46px);margin:.35em 0}}
header,article{{padding:24px;border-radius:18px}}header{{background:#153c32;color:white}}
section{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(240px,100%),1fr));gap:14px;margin:18px 0}}
article{{background:white;border:1px solid #cad9d1}}small{{letter-spacing:.12em}}footer{{border-top:1px solid #dae3dd;padding-top:12px}}
a{{color:#125e4d}}</style><main><header><small>HOME ASSISTANT</small><h1>WhatsApp connections</h1>
Gateway process running · Uptime {minutes} min</header><section>{cards}</section>
Checked {stamp} · <a href="./">Refresh status</a></main></html>'''.encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'")
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def start(options):
    server = Dashboard(('0.0.0.0', 8100), Handler)
    server.options = options
    server.started = monotonic()
    Thread(target=server.serve_forever, daemon=True).start()
    return server
