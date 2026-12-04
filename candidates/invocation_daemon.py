"""Explicit unprivileged durable publisher; no automatic HA activation.

Credentials arrive only on stdin. Parent passes a bound private datagram socket;
no new socket, alias registry, queue, permissions or maintenance grant is created.
"""
import argparse
import contextlib
import json
import math
import os
from pathlib import Path
import re
import selectors
import signal
import socket
import stat
import sys
import threading
import time

from invocation_lifecycle import InvocationPublisherOwner
from invocation_registry import load_registry
from cloud_maintenance_gate import MaintenanceError

READY = 'invocation_publisher_ready'


def _pairs(items):
    result = {}
    for key,value in items:
        if key in result: raise ValueError()
        result[key] = value
    return result


def read_configuration(fd, timeout=5):
    if type(timeout) not in (float,int) or not math.isfinite(timeout) or not 0 < timeout <= 10:
        raise MaintenanceError('Invalid publisher configuration deadline')
    data = bytearray(); deadline = time.monotonic()+timeout
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(fd,selectors.EVENT_READ)
            while True:
                remaining = deadline-time.monotonic()
                if remaining <= 0 or not selector.select(remaining): raise ValueError()
                part = os.read(fd, min(4096,65537-len(data)))
                if not part: break
                data.extend(part)
                if len(data)>65536: raise ValueError()
        return json.loads(data.decode('utf-8'),object_pairs_hook=_pairs,
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except Exception:
        raise MaintenanceError('Private publisher configuration unavailable') from None


def _configuration(value):
    from slack_signal import parse_watches,valid_webhook
    fields = {'webhook','bot_token','channel','watch_chat','watch_map','account_label'}
    if (type(value) is not dict or set(value)!=fields
            or any(type(item) is not str or len(item)>32768 for item in value.values())):
        raise MaintenanceError('Invalid publisher configuration')
    label=value['account_label'].strip().upper()
    if re.fullmatch(r'[A-Z][A-Z0-9_-]{0,31}',label) is None: raise MaintenanceError('Invalid publisher label')
    parse_watches(value['watch_chat'],value['watch_map'])
    if value['bot_token']:
        if (not value['bot_token'].startswith('xoxb-') or len(value['bot_token'])>4096
                or any(ord(c)<33 or ord(c)>126 for c in value['bot_token'])
                or re.fullmatch(r'[CG][A-Z0-9]+',value['channel']) is None): raise MaintenanceError('Invalid publisher bot configuration')
    elif not valid_webhook(value['webhook']): raise MaintenanceError('Invalid publisher webhook')
    return label


def _event_socket(event_socket, path):
    path=Path(path)
    info=path.lstat();parent=path.parent.lstat()
    if (not path.is_absolute() or path.parent!=path.parent.resolve(strict=True)
            or not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=os.geteuid()
            or stat.S_IMODE(parent.st_mode)!=0o700
            or not stat.S_ISSOCK(info.st_mode) or info.st_uid!=os.geteuid()
            or stat.S_IMODE(info.st_mode)!=0o600
            or event_socket.family!=socket.AF_UNIX or event_socket.getsockopt(socket.SOL_SOCKET,socket.SO_TYPE)!=socket.SOCK_DGRAM
            or event_socket.getsockname()!=str(path)):
        raise MaintenanceError('Private publisher event socket unavailable')


def run(directory, registry_directory, account, configuration, event_socket, event_path, stop, ready):
    """Own the supplied socket through exit; sends use existing Slack publisher."""
    from slack_signal import run as publish_loop
    owner=None
    try:
        label=_configuration(configuration)
        _event_socket(event_socket,event_path)
        registry=load_registry(registry_directory,account)
        owner=InvocationPublisherOwner(Path(directory)/'invocations',Path(directory)/'publisher',account,label)
        owner.stop=stop
        if stop.is_set(): return 0
        def bind(registry,account_label,publish):
            dispatcher=owner(registry,account_label,publish)
            ready()
            return dispatcher
        # Publisher diagnostics are generic, but cannot share the readiness pipe.
        with contextlib.redirect_stdout(sys.stderr):
            publish_loop('',configuration['webhook'],configuration['watch_chat'],stop,
                configuration['bot_token'],configuration['channel'],configuration['watch_map'],
                event_socket,label,registry,None,invocation_factory=bind)
        return 0 if stop.is_set() and owner.bound else 1
    finally:
        event_socket.close()
        if owner is not None and not owner.close(30):
            raise MaintenanceError('Publisher shutdown requires review')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--account',required=True)
    parser.add_argument('--event-fd',type=int,required=True)
    parser.add_argument('--event-path',default='/data/store/dot-events.sock')
    parser.add_argument('--directory',default='/data/cloud-maintenance')
    parser.add_argument('--registry-directory',default='/data/store/invocation-registry')
    args=parser.parse_args()
    stop=threading.Event()
    for event in (signal.SIGTERM,signal.SIGINT): signal.signal(event,lambda *_:stop.set())
    event_socket=None
    try:
        configuration=read_configuration(0)
        event_socket=socket.socket(fileno=args.event_fd)
        return run(args.directory,args.registry_directory,args.account,configuration,event_socket,
            args.event_path,stop,lambda:os.write(1,(READY+'\n').encode()))
    except Exception:
        print('Durable publisher unavailable; review configuration and pending state.',file=sys.stderr,flush=True)
        return 1
    finally:
        if event_socket is not None:event_socket.close()


if __name__=='__main__':raise SystemExit(main())
