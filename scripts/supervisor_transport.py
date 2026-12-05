"""Explicitly supplied Supervisor credentials; internal HA network only.

Not startup-wired, not an MCP tool and not an authorization source. Use only
behind the approved rollout coordinator. No environment/token discovery.
"""
import http.client
import json
import re
import socket
import threading
import time


class SupervisorTransportError(ValueError):
    pass


class SupervisorTransport:
    MAX_RESPONSE = 1024 * 1024

    def __init__(self, token, timeout=15):
        if (type(token) is not str or not re.fullmatch(r'[\x21-\x7e]{32,4096}', token)
                or type(timeout) not in (int, float) or not 0 < timeout <= 30):
            raise SupervisorTransportError('Invalid Supervisor transport configuration')
        self._token, self._timeout = token, timeout

    def _allowed(self, method, path, payload):
        valid = False
        if type(path) is str:
            if method == 'GET' and re.fullmatch(r'/jobs/[A-Za-z0-9_-]{1,128}', path) and payload is None:
                valid = True
            if method == 'POST' and re.fullmatch(r'/store/addons/[A-Za-z0-9_-]{1,128}/(install|update)', path):
                expected = {'background': True}
                if path.endswith('/update'): expected['backup'] = False
                valid = (type(payload) is dict and payload == expected
                         and all(type(value) is bool for value in payload.values()))
        return valid

    def __call__(self, method, path, payload):
        if not self._allowed(method, path, payload):
            raise SupervisorTransportError('Unsupported Supervisor request')
        body = None if payload is None else json.dumps(payload, separators=(',', ':')).encode()
        # Fixed Supervisor API address on HA's internal app network. No DNS,
        # proxy variables, caller-controlled origins, redirects or retries.
        conn = http.client.HTTPConnection('172.30.32.2', 80, timeout=self._timeout)
        deadline = time.monotonic() + self._timeout
        expired = threading.Event()
        sockets = []
        def abort():
            expired.set()
            for sock in sockets:
                try: sock.shutdown(socket.SHUT_RDWR)
                except OSError: pass
        timer = threading.Timer(self._timeout, abort)
        timer.daemon = True
        timer.start()
        try:
            conn.connect()
            sockets.append(conn.sock)  # Retain even when HTTPConnection detaches it.
            if expired.is_set() or time.monotonic() >= deadline: raise ValueError()
            conn.request(method, path, body, {'Authorization': 'Bearer ' + self._token,
                         'Content-Type': 'application/json', 'Accept': 'application/json',
                         'Accept-Encoding': 'identity'})
            response = conn.getresponse()
            if response.status != 200: raise ValueError()
            headers = response.getheaders()
            lengths = [v for k,v in headers if k.lower() == 'content-length']
            if (len(lengths) > 1 or (lengths and (not lengths[0].isascii()
                    or not lengths[0].isdecimal() or int(lengths[0]) > self.MAX_RESPONSE))):
                raise ValueError()
            transfers = [v for k,v in headers if k.lower() == 'transfer-encoding']
            if transfers and (lengths or transfers != ['chunked']): raise ValueError()
            if (response.getheader('Content-Encoding', 'identity') != 'identity'
                    or response.getheader('Content-Type', '').split(';')[0].strip() != 'application/json'):
                raise ValueError()
            raw = bytearray()
            while True:
                if expired.is_set() or time.monotonic() >= deadline: raise ValueError()
                chunk = response.read1(min(8192, self.MAX_RESPONSE + 1 - len(raw)))
                if not chunk: break
                raw.extend(chunk)
                if len(raw) > self.MAX_RESPONSE: raise ValueError()
            if lengths and len(raw) != int(lengths[0]): raise ValueError()
            if expired.is_set() or time.monotonic() >= deadline: raise ValueError()
            return bytes(raw)
        except Exception:
            # An error can follow a successful mutation. The journal owns
            # reconciliation; never echo credentials/backend errors or resend.
            raise SupervisorTransportError('Supervisor request unavailable; reconcile before retrying') from None
        finally:
            timer.cancel()
            conn.close()
            for sock in sockets:
                sock.close()


class SupervisorInventoryTransport(SupervisorTransport):
    """Read-only exact-app inventory, separate from rollout mutation transport.

    Raw info responses can contain secrets. Only trusted private collection code
    may consume them; never print/log these bodies. No automatic token loading.
    """
    def __init__(self, token, slugs, timeout=15):
        if (type(slugs) not in (list, tuple) or len(slugs) != 3
                or any(type(s) is not str or re.fullmatch(r'[A-Za-z0-9_-]{1,128}', s) is None for s in slugs)
                or len(set(slugs)) != 3):
            raise SupervisorTransportError('Invalid inventory bindings')
        super().__init__(token, timeout)
        self._routes = frozenset(path for slug in slugs
            for path in ('/addons/'+slug+'/info', '/store/addons/'+slug))

    def _allowed(self, method, path, payload):
        return method == 'GET' and type(path) is str and path in self._routes and payload is None


class SupervisorBackupReviewTransport(SupervisorTransport):
    """Exact named-backup metadata GET only; no list, download or mutation."""
    def __init__(self, token, backup_slug, timeout=10):
        if type(backup_slug) is not str or re.fullmatch(r'[A-Za-z0-9_-]{1,128}',backup_slug) is None:
            raise SupervisorTransportError('Invalid backup binding')
        super().__init__(token,timeout)
        self._route='/backups/'+backup_slug+'/info'

    def _allowed(self, method, path, payload):
        return method=='GET' and type(path) is str and path==self._route and payload is None


class SupervisorOperatorTransport(SupervisorInventoryTransport):
    """Bound inventory + rollout transport for the private journaled coordinator.

    Exactly three app slugs; no backup, options, start/stop or general API access.
    Job IDs must still be bound by SupervisorRolloutAdapter before polling. This
    class performs no discovery, approval checks or requests during construction.
    """
    def __init__(self,token,slugs,timeout=15):
        bound=tuple(slugs) if type(slugs) in (list,tuple) else slugs
        super().__init__(token,bound,timeout)
        self._mutations=frozenset('/store/addons/'+slug+'/'+operation
                                 for slug in bound for operation in ('install','update'))

    def _allowed(self,method,path,payload):
        if super()._allowed(method,path,payload):return True
        if method=='POST' and (type(path) is not str or path not in self._mutations):return False
        return SupervisorTransport._allowed(self,method,path,payload)
