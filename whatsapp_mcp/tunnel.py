"""Supervise the optional shared tunnel independently of WhatsApp workers."""
import re
import subprocess
import time

from runtime_config import (
    PROCESS_SHUTDOWN_SECONDS, PROCESS_STABLE_SECONDS, SHARED_MCP_PORT,
    TUNNEL_INITIAL_RETRY_SECONDS, TUNNEL_MAX_RETRY_SECONDS, TUNNEL_UID,
)
from runtime_lifecycle import wait_or_kill


class Tunnel:
    def __init__(self, options, port=SHARED_MCP_PORT):
        tunnel_id = options.get('shared_tunnel_id', '')
        key = options.get('shared_tunnel_runtime_key', '')
        bearer = options.get('shared_cloud_token', '')
        if (not re.fullmatch('tunnel_[a-z0-9]{32}', tunnel_id)
                or not all(isinstance(v, str) and re.fullmatch('[!-~]{32,512}', v) for v in (key, bearer))
                or key == bearer):
            raise ValueError('Invalid shared tunnel configuration')
        self.argv = ['/usr/local/bin/tunnel-client', 'run', '--control-plane.tunnel-id', tunnel_id,
                     '--mcp.server-url', f'http://127.0.0.1:{port}/mcp',
                     '--mcp.extra-headers', 'Authorization: env:MCP_UPSTREAM_AUTHORIZATION',
                     '--mcp.oauth-discovery=disabled', '--control-plane.poll-channel=main',
                     '--health.listen-addr', '127.0.0.1:0']
        self.env = {'CONTROL_PLANE_API_KEY':key, 'MCP_UPSTREAM_AUTHORIZATION':'Bearer ' + bearer}
        if options.get('forward_client_authorization') is True:
            offset = self.argv.index('--mcp.extra-headers')
            del self.argv[offset:offset+2]
            del self.env['MCP_UPSTREAM_AUTHORIZATION']
        self.process = None
        self.retry_at = 0
        self.delay = TUNNEL_INITIAL_RETRY_SECONDS
        self.started = 0

    def reconcile(self):
        now = time.monotonic()
        if self.process is not None:
            if self.process.poll() is None:
                if now - self.started >= PROCESS_STABLE_SECONDS:
                    self.delay = TUNNEL_INITIAL_RETRY_SECONDS
                return
            self.process = None
            self.retry_at = now + self.delay
            self.delay = min(TUNNEL_MAX_RETRY_SECONDS, self.delay * 2)
        if now < self.retry_at:
            return
        try:
            self.process = subprocess.Popen(self.argv, env=self.env, cwd='/tmp', user=TUNNEL_UID,
                group=TUNNEL_UID, extra_groups=[], umask=0o077, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.started = now
        except OSError:
            self.retry_at = now + self.delay
            self.delay = min(TUNNEL_MAX_RETRY_SECONDS, self.delay * 2)

    def status(self):
        return 'Tunnel client running' if self.process and self.process.poll() is None else 'Tunnel client restarting'

    def close(self):
        if self.process:
            self.process.terminate()
            wait_or_kill(self.process, PROCESS_SHUTDOWN_SECONDS)
