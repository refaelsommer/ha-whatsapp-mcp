"""Own acquired services until normal shutdown or a partial startup failure."""
from contextlib import ExitStack
from threading import Thread

MONITOR_JOIN_SECONDS = 2


class RuntimeLifecycle(ExitStack):
    def __init__(self, stop):
        super().__init__()
        self.stop = stop

    def __exit__(self, *exc):
        self.stop.set()
        return super().__exit__(*exc)

    def own_listener(self, server):
        # Close bound sockets even if later configuration fails before serve().
        self.callback(server.server_close)
        return server

    def serve(self, server):
        Thread(target=server.serve_forever, daemon=True).start()
        # shutdown() waits for serve_forever(); only register after starting.
        self.callback(server.shutdown)

    def monitor(self, target, *args):
        thread = Thread(target=target, args=args, daemon=True)
        thread.start()
        self.callback(thread.join, MONITOR_JOIN_SECONDS)
