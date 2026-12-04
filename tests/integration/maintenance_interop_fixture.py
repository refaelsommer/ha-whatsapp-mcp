"""Test-only stdin-controlled Python controller for the real Go Unix client.

No live configuration is loaded. Tokens below are public synthetic fixtures.
The control channel is an inherited pipe, never a network/admin endpoint.
"""
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from cloud_maintenance_gate import MaintenanceGate, MaintenanceError
from cloud_maintenance_rpc import MaintenanceSocket


def main():
    gates, sockets = [], []
    with tempfile.TemporaryDirectory(prefix='interop-', dir='/tmp') as root:
        try:
            paths = []
            for label in ('a', 'b'):
                gate = MaintenanceGate(Path(root) / label, 'person-' + label, initialize=True)
                gates.append(gate)
                gate.release_after_review('initial_setup', '0' * 64)
                path = str(Path(root) / label / 'ipc')
                server = MaintenanceSocket(path, gate, {
                    'go': {'token': label * 32, 'kinds': ['download']},
                    'other': {'token': label.upper() * 32, 'kinds': ['download']},
                })
                sockets.append(server)
                server.start()
                paths.append(path)
            print(json.dumps(paths), flush=True)
            assert sys.stdin.readline().strip() == 'drain'
            for gate in gates:
                assert gate.status()['active'] == 1
                gate.drain('test_cycle')
                try:
                    gate.hold('test_cycle')
                except MaintenanceError:
                    pass
                else:
                    raise AssertionError('held with active work')
            print('draining', flush=True)
            assert sys.stdin.readline().strip() == 'verify'
            a, b = gates
            assert a.status()['completed'] == 1 and a.status()['active'] == 0
            a.hold('test_cycle')
            assert b.status()['unknown'] == 1 and b.status()['active'] == 0
            try:
                b.hold('test_cycle')
            except MaintenanceError:
                pass
            else:
                raise AssertionError('held with unknown work')
            print('verified', flush=True)
        finally:
            for server in sockets:
                server.close()
            for gate in gates:
                gate.close()


if __name__ == '__main__':
    main()
