"""Offline HTTP transfer. Measure the client alone in a fresh process, with no WhatsApp credentials."""
from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
import json
import multiprocessing as mp
from pathlib import Path
import resource
import secrets
import sys
import threading
import time
from unittest.mock import patch

from check_audio_transfer import Transfer, CloudServer, Handler, CHAT_MEDIA, MiB

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "clients"))
from video_document_client import download_document


def client(address, token, alias, limit, parallel, results):
    def call(**args):
        params = dict(name='person_a__'+CHAT_MEDIA, arguments=args)
        with closing(HTTPConnection(*address, timeout=60)) as conn:
            conn.request('POST', '/mcp', json.dumps(dict(jsonrpc='2.0', id=args['byte_offset'],
                         method='tools/call', params=params)),
                         headers={'Authorization':'Bearer '+token, 'Content-Type':'application/json'})
            return json.load(conn.getresponse())['result']

    started = time.monotonic()
    with download_document(call, alias, 'source', client_limit=limit, parallel=parallel,
                           transfer_key=secrets.token_hex(32)) as output:
        elapsed = time.monotonic()-started
        digest = sha256()
        for block in iter(lambda:output.read(MiB), b''):
            digest.update(block)
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        results.send((output.tell(), digest.digest(), elapsed, peak/(MiB if sys.platform == 'darwin' else 1024)))


def benchmark(size, limit, parallel, delay):
    case = Transfer()
    case.setUp()
    case.setup_source(size)
    lock = threading.Lock()
    active = peak = pages = 0

    class Catalog:
        def call_tool(self, name, args):
            nonlocal active, peak, pages
            with lock:
                active += 1
                peak = max(peak, active)
            try:
                response = case.reader.read_media(CHAT_MEDIA, args, case.binding, 'fixture@g.us')
                if 'base64' in response.get('structuredContent', {}):
                    with lock:
                        pages += 1
                time.sleep(delay)
                return response
            finally:
                with lock:
                    active -= 1

    token = secrets.token_hex(32)
    ctx = mp.get_context('spawn')
    try:
        with CloudServer(0, token, Catalog()) as server, patch.object(Handler, 'trace'):
            thread = threading.Thread(target=server.serve_forever, args=(0.01,))
            thread.start()
            try:
                with_receive, with_send = ctx.Pipe(duplex=False)
                with with_receive, with_send:
                    process = ctx.Process(target=client, args=(server.server_address, token, case.binding[2],
                                                                limit, parallel, with_send))
                    process.start()
                    process.join(300)
                    if process.is_alive():
                        process.kill()
                        process.join()
                        raise TimeoutError('Synthetic transfer stalled')
                    assert process.exitcode == 0
                    count, digest, elapsed, rss = with_receive.recv()
                assert count == size and digest == case.body.digest.digest()
                assert pages == (size+limit-1)//limit and case.reader.audio.current is None
                print(f'{size=} {limit=} {parallel=} {pages=} {peak=} {elapsed=:.2f}s client RSS {rss:.2f} MiB SHA verified', flush=True)
            finally:
                server.shutdown()
                thread.join()
    finally:
        case.tearDown()
        case.doCleanups()


if __name__ == '__main__':
    size = 1_988_549_075 if '--large' in sys.argv else 80*MiB+123
    for limit in (5*MiB, 2*MiB, MiB):
        benchmark(size, limit, True, 0.05)
