"""HAOS adapter: private authenticated MCP, isolated persistent SQLite, QR in HA ingress."""
import http.server
import json
import os
import pathlib
import secrets
import signal
import subprocess
import threading
import urllib.error
import urllib.request

DATA = pathlib.Path("/data")
UID = 65532
GID = 65532

def options():
    with (DATA / "options.json").open() as f:
        return json.load(f)

def load_token():
    path = DATA / "mcp-token"
    if path.exists():
        return path.read_text().strip()
    token = secrets.token_hex(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(token)
    return token

def main():
    cfg = options()
    token = cfg.get("mcp_token", "").strip() or load_token()
    if len(token) < 32:
        raise SystemExit("Invalid stored MCP token")
    store = DATA / "store"
    store.mkdir(mode=0o700, exist_ok=True)
    os.chown(store, UID, GID)
    os.chmod(store, 0o700)
    env = dict(os.environ)
    env.update(
        WHATSAPP_MCP_TOKEN=token,
        WHATSAPP_MCP_ADDR="0.0.0.0:8080",
        DATABASE_URL="sqlite:///data/store/whatsapp.db",
        WHATSAPP_MCP_LOG_LEVEL="warn",
        WHATSAPP_MCP_READ_ONLY="true",
        WHATSAPP_MCP_EXPIRE_DISAPPEARING="true",
        WHATSAPP_MCP_ENABLE_GROUP_ADMIN="false",
        WHATSAPP_MCP_ALLOW_INVITE_LINKS="false",
        WHATSAPP_MCP_ALLOW_STATUS="false",
    )
    proc = subprocess.Popen(
        ["su-exec", f"{UID}:{GID}", "/usr/local/bin/whatsapp-mcp"], env=env
    )

    class Ingress(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            # Supervisor ingress is the only mapped route to this server;
            # never forward MCP, storage, tokens or arbitrary paths here.
            if self.client_address[0] != "172.30.32.2":
                self.send_error(403)
                return
            if self.path == "/" or self.path.startswith("/?"):
                body = b"""<!doctype html><meta charset="utf-8"><title>WhatsApp MCP</title>
<h1>WhatsApp MCP</h1><p>Scan using WhatsApp Linked Devices only if pairing is required.</p>
<img src="pair" alt="Pairing QR code"><p>If already connected, no QR is available.</p>
<p><a href="health">Connection health</a></p><button onclick="location.reload()">Refresh</button>"""
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path not in ("/pair", "/health"):
                self.send_error(404)
                return
            url = "http://127.0.0.1:8080/" + ("pair" if self.path == "/pair" else "healthz")
            req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    data = r.read(512 * 1024 + 1)
                    if len(data) > 512 * 1024:
                        self.send_error(502)
                        return
                    self.send_response(r.status)
                    self.send_header("Content-Type", r.headers.get("Content-Type", "text/plain"))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    self.wfile.write(data)
            except urllib.error.HTTPError as e:
                self.send_error(e.code, "Pairing is not available" if self.path == "/pair" else "Unavailable")
            except OSError:
                self.send_error(503, "Starting, retry in a moment")

    ingress_server = http.server.ThreadingHTTPServer(("0.0.0.0", 8099), Ingress)
    threading.Thread(target=ingress_server.serve_forever, daemon=True).start()
    def stop(*_):
        proc.terminate()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    code = proc.wait()
    ingress_server.shutdown()
    return code

if __name__ == "__main__":
    raise SystemExit(main())
