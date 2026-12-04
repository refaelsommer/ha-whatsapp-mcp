"""HAOS adapter: private authenticated MCP, isolated persistent SQLite, QR in HA ingress."""
import http.server
import ipaddress
import json
import os
import pathlib
import secrets
import signal
import socket
import subprocess
import threading
import urllib.error
import urllib.request
from slack_signal import run as run_slack_signal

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
    media_tmp = store / "media-tmp"
    media_tmp.mkdir(mode=0o700, exist_ok=True)
    os.chown(media_tmp, UID, GID)
    os.chmod(media_tmp, 0o700)
    # Clean only our temporary transfer files after a restart.
    for stale in list(media_tmp.glob("wa-media-*")) + list(media_tmp.glob("wa-upload-*")):
        if stale.is_file() and not stale.is_symlink():
            stale.unlink()
    allow_send = cfg.get("allow_send", False) is True
    recipients = cfg.get("allowed_recipients", "").strip()
    registry_path = DATA / "slack-watch-chats.json"
    # The Go MCP runs unprivileged and must read existing and future mappings.
    if registry_path.exists():
        os.chown(registry_path, UID, GID)
        os.chmod(registry_path, 0o600)
    env = dict(os.environ)
    env.update(
        TMPDIR=str(media_tmp),
        HA_DOT_WATCH_REGISTRY=str(registry_path),
        HA_DOT_INVOCATION_SEND="true",
        HA_DOT_CLOUD_READ_IDENTITY="true" if cfg.get("cloud_read_identity", False) is True else "false",
        HA_DOT_CLOUD_WRITE_PREFLIGHT="true" if cfg.get("cloud_write_preflight", False) is True else "false",
        WHATSAPP_MCP_TOKEN=token,
        HA_DOT_INVOCATION_NAMES=cfg.get("invocation_names", "העוזר האישי שלי,דוט שלי"),
        WHATSAPP_MCP_ADDR="127.0.0.1:8080",
        DATABASE_URL="sqlite:///data/store/whatsapp.db",
        WHATSAPP_MCP_LOG_LEVEL="warn",
        WHATSAPP_MCP_READ_ONLY="false" if allow_send else "true",
        WHATSAPP_MCP_ALLOW_RECIPIENTS=recipients,
        WHATSAPP_MCP_EXPIRE_DISAPPEARING="true",
        WHATSAPP_MCP_ENABLE_GROUP_ADMIN="false",
        WHATSAPP_MCP_ALLOW_INVITE_LINKS="false",
        WHATSAPP_MCP_ALLOW_STATUS="false",
    )
    # Local event datagrams carry only the canonical chat identifier. The
    # socket is in the private store, inaccessible outside the add-on.
    event_socket = None
    webhook = cfg.get("slack_webhook", "").strip()
    bot_token = cfg.get("slack_bot_token", "").strip()
    watch_jid = cfg.get("slack_watch_chat", "").strip()
    watch_map = cfg.get("slack_watch_chats", "").strip()
    if webhook or bot_token:
        event_path = store / "dot-events.sock"
        if event_path.exists():
            if not event_path.is_socket():
                raise SystemExit("Unexpected activity socket path")
            event_path.unlink()
        event_socket = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        event_socket.bind(str(event_path))
        os.chown(event_path, UID, GID)
        os.chmod(event_path, 0o600)
        env["HA_DOT_EVENT_SOCKET"] = str(event_path)
    proc = subprocess.Popen(
        ["su-exec", f"{UID}:{GID}", "/usr/local/bin/whatsapp-mcp"], env=env
    )

    tls = None
    tls_host = cfg.get("tls_host", "").strip()
    cert = DATA / "tls-cert.pem"
    key = DATA / "tls-key.pem"
    if tls_host:
        ipaddress.ip_address(tls_host)  # only explicitly configured IPs
        if not cert.exists() or not key.exists() or not (DATA / "tls-host").exists() or (DATA / "tls-host").read_text() != tls_host:
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:3072", "-sha256", "-nodes", "-days", "365",
                "-keyout", str(key), "-out", str(cert), "-subj", "/CN=" + tls_host,
                "-addext", "subjectAltName=IP:" + tls_host], check=True,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            os.chmod(key, 0o600)
            (DATA / "tls-host").write_text(tls_host)
        # Expose exactly /mcp over TLS; upstream enforces bearer authentication.
        conf = pathlib.Path("/tmp/mcp-nginx.conf")
        conf.write_text("""pid /tmp/mcp-nginx.pid;
events { worker_connections 32; }
http {
    access_log off;
    error_log stderr warn;
    server {
        listen 8443 ssl;
        ssl_certificate /data/tls-cert.pem;
        ssl_certificate_key /data/tls-key.pem;
        ssl_protocols TLSv1.2 TLSv1.3;
        client_max_body_size 1m;
        location = /mcp {
            proxy_pass http://127.0.0.1:8080;
            proxy_http_version 1.1;
            proxy_set_header Host 127.0.0.1:8080;
            proxy_set_header Connection "";
            proxy_buffering off;
            proxy_read_timeout 3700s;
            proxy_send_timeout 3700s;
            send_timeout 3700s;
        }
        location = /media-download {
            proxy_pass http://127.0.0.1:8080;
            proxy_http_version 1.1;
            proxy_set_header Host 127.0.0.1:8080;
            proxy_set_header Connection "";
            proxy_buffering off;
            proxy_read_timeout 1200s;
            send_timeout 1200s;
        }
        location / { return 404; }
    }
}
""")
        subprocess.run(["nginx", "-t", "-c", str(conf)], check=True)
        tls = subprocess.Popen(["nginx", "-g", "daemon off;", "-c", str(conf)])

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
            if self.path == "/certificate" and tls_host and cert.exists():
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(cert.read_bytes())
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
    signal_stop = threading.Event()
    webhook = cfg.get("slack_webhook", "").strip()
    watch_jid = cfg.get("slack_watch_chat", "").strip()
    bot_token = cfg.get("slack_bot_token", "").strip()
    slack_channel = cfg.get("slack_channel", "").strip()
    watch_map = cfg.get("slack_watch_chats", "").strip()
    if webhook or bot_token:
        threading.Thread(target=run_slack_signal, args=(token, webhook, watch_jid, signal_stop, bot_token, slack_channel, watch_map, event_socket, cfg.get("account_label", "PERSONAL_A"), registry_path, (UID, GID)), daemon=True).start()
    def stop(*_):
        signal_stop.set()
        proc.terminate()
        if tls is not None:
            tls.terminate()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    code = proc.wait()
    ingress_server.shutdown()
    if tls is not None and tls.poll() is None:
        tls.terminate()
    return code

if __name__ == "__main__":
    raise SystemExit(main())
