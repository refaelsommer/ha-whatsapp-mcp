"""Presentation-only ingress process; prepared HTML arrives on private stdin.

No options/token loading, file serving, report generation or HA API access. The
trusted launcher is responsible for redacting and authenticating the view.
"""
import argparse
import os
import selectors
import signal
import sys
import threading
import time

from setup_ingress import MAX_PAGE_BYTES, SetupIngressServer

READY = 'setup_presentation_ready'


def read_page(stream, timeout=5):
    deadline=time.monotonic()+timeout
    raw=bytearray()
    with selectors.DefaultSelector() as selector:
        selector.register(stream,selectors.EVENT_READ)
        while True:
            remaining=deadline-time.monotonic()
            if remaining<=0 or not selector.select(remaining):raise ValueError()
            part=os.read(stream.fileno(),min(8192,MAX_PAGE_BYTES+1-len(raw)))
            if not part:break
            raw.extend(part)
            if len(raw)>MAX_PAGE_BYTES:raise ValueError()
    if not raw:raise ValueError()
    bytes(raw).decode('utf-8')
    return bytes(raw)


def run(page,stop,ready,*,host='0.0.0.0',port=8099):
    server=SetupIngressServer((host,port),page)
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    try:
        thread.start()
        if not thread.is_alive():raise RuntimeError()
        ready()
        while not stop.wait(.1):
            if not thread.is_alive():raise RuntimeError()
        return 0
    finally:
        if thread.ident is not None:
            server.shutdown();thread.join(timeout=3)
        server.server_close()
        if thread.is_alive():raise RuntimeError()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host',default='0.0.0.0')
    parser.add_argument('--port',default=8099,type=int)
    args=parser.parse_args()
    stop=threading.Event()
    for event in (signal.SIGTERM,signal.SIGINT):signal.signal(event,lambda *_:stop.set())
    try:
        page=read_page(sys.stdin.buffer)
        if stop.is_set():return 0
        return run(page,stop,lambda:print(READY,flush=True),host=args.host,port=args.port)
    except Exception:
        print('Setup presentation unavailable.',file=sys.stderr,flush=True)
        return 1


if __name__=='__main__':raise SystemExit(main())
