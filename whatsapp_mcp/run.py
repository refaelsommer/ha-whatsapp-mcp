"""Start the single HA app's local account manager and ingress UI."""
import json
import os
from pathlib import Path
import signal
from threading import Event, Thread

from accounts import Accounts
from cloud_listener import CloudServer
from scoped_endpoint import configured_catalog
from dashboard import Dashboard
from workers import Workers


def main():
    root = Path('/data')
    os.umask(0o077)
    storage = root / 'workers'
    storage.mkdir(exist_ok=True)
    # Workers may traverse this parent, but only their own directory is readable.
    storage.chmod(0o711)
    options_file = root / 'options.json'
    if options_file.exists():
        options_file.chmod(0o600)
    options = json.loads(options_file.read_text()) if options_file.exists() else {}
    accounts = Accounts(root / 'registry', reserve_legacy=options.get('reserve_existing_accounts') is True)
    workers = Workers(accounts, storage)
    stop = Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    server = Dashboard(('0.0.0.0', 8100), accounts, workers)
    cloud = None
    if options.get('shared_cloud_enabled') is True:
        try:
            catalog = configured_catalog(json.loads(options['shared_cloud_routes']))
            cloud = CloudServer(18120, options['shared_cloud_token'], catalog)
        except (KeyError, TypeError, ValueError, OSError):
            server.server_close()
            raise SystemExit('Invalid private shared cloud configuration') from None
        Thread(target=cloud.serve_forever, daemon=True).start()
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        while not stop.is_set():
            workers.reconcile()
            stop.wait(0.5)
    finally:
        if cloud:
            cloud.shutdown()
            cloud.server_close()
        server.shutdown()
        server.server_close()
        workers.close()


if __name__ == '__main__':
    main()
