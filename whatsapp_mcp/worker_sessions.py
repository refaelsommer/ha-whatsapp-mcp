"""Account-bound health and pairing reads for the ingress dashboard."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import dataclass
from http.client import HTTPException
from typing import Union

from runtime_config import SLOTS
from http_response import ResponseBodyError, read_bounded_body
from worker_http import WorkerConnection

HEALTH_TIMEOUT_SECONDS = 2
HEALTH_BODY_BYTES = 32
PAIRING_TIMEOUT_SECONDS = 3
MAX_PAIRING_IMAGE_BYTES = 512 * 1024


@dataclass(frozen=True)
class PairingResponse:
    status: int
    body: Union[str, bytes]
    content_type: str = 'text/html; charset=utf-8'


class WorkerSessions:
    def __init__(self, workers, connection=WorkerConnection):
        self.workers = workers
        self.connection = connection

    @contextmanager
    def _get(self, ref, worker, path, timeout):
        with closing(self.connection(ref, timeout=timeout)) as conn:
            conn.request('GET', path, headers={'Authorization': 'Bearer ' + worker.token})
            with conn.getresponse() as response:
                yield response

    def health(self, ref):
        worker = self.workers.running.get(ref)
        if not worker or worker.process.poll() is not None:
            return 'Worker starting'
        try:
            with self._get(ref, worker, '/healthz', HEALTH_TIMEOUT_SECONDS) as response:
                if response.status == 503:
                    return 'Signed out'
                if response.status != 200:
                    return 'Health check unavailable'
                state = read_bounded_body(response, HEALTH_BODY_BYTES).strip()
                return {b'ok': 'Logged in', b'pairing': 'Awaiting QR scan'}.get(state, 'Unknown session state')
        except ResponseBodyError:
            return 'Health check unavailable'
        except (OSError, HTTPException):
            return 'Worker starting'

    def health_by_account(self, refs):
        refs = tuple(refs)
        with ThreadPoolExecutor(max_workers=len(SLOTS)) as pool:
            return dict(zip(refs, pool.map(self.health, refs)))

    def pairing_qr(self, ref):
        worker = self.workers.running.get(ref)
        if not worker or worker.process.poll() is not None:
            return PairingResponse(503, 'Worker starting. Refresh in a moment.')
        try:
            with self._get(ref, worker, '/pair', PAIRING_TIMEOUT_SECONDS) as response:
                if response.status != 200:
                    return PairingResponse(503, 'Pairing QR unavailable. Return to accounts or refresh.')
                if response.headers.get_content_type() != 'image/png':
                    return PairingResponse(502, 'Unexpected pairing response')
                payload = read_bounded_body(response, MAX_PAIRING_IMAGE_BYTES)
                return PairingResponse(200, payload, 'image/png')
        except ResponseBodyError:
            return PairingResponse(502, 'Unexpected pairing response')
        except (OSError, HTTPException):
            return PairingResponse(503, 'Pairing service starting. Refresh in a moment.')
