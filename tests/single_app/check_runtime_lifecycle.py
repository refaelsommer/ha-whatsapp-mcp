"""Exercise real bound listeners without production workers, routes or credentials."""
from contextlib import ExitStack
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
import run
from runtime_lifecycle import RuntimeLifecycle
from services_provider import ServicesProvider


class RuntimeTests(TestCase):
    def run_fixture(self, options, *, failure=None):
        with ExitStack() as stack:
            root = Path(stack.enter_context(TemporaryDirectory()))
            storage = root / 'workers'
            stop = Event()
            services = ServicesProvider.create(root, storage, options)
            sockets = []
            run_dashboard = run.Dashboard
            for name in ('Dashboard', 'CloudServer'):
                factory = getattr(run, name)
                def listener(*args, factory=factory, **kwargs):
                    if factory is run_dashboard:
                        args = (('127.0.0.1', 0), *args[1:])
                    server = factory(*args, **kwargs)
                    sockets.append(server.socket)
                    return server
                stack.enter_context(patch.object(run, name, side_effect=listener))
            for name in ('DASHBOARD_PORT', 'SHARED_MCP_PORT'):
                stack.enter_context(patch.object(run, name, 0))
            stack.enter_context(patch.object(run, 'configured_catalog',
                return_value=SimpleNamespace(endpoints={}, invocation_providers={})))
            stack.enter_context(patch('drive_admin.listen'))
            stack.enter_context(patch.object(services.workers, 'reconcile', side_effect=stop.set))
            stack.enter_context(patch.object(run, 'POLICY_REFRESH_SECONDS', 0))
            refresh = stack.enter_context(patch.object(run, 'refresh_write_routes',
                                                      side_effect=subprocess.TimeoutExpired('fixture', 1)))
            if failure:
                context = self.assertRaisesRegex(ValueError, failure)
            else:
                context = self.assertLogs(level='WARNING')
            with context, RuntimeLifecycle(stop) as lifecycle:
                run.run_services(root, storage, options, services, lifecycle)
            self.assertTrue(stop.is_set())
            self.assertEqual(len(sockets), 2)
            self.assertTrue(all(sock.fileno() == -1 for sock in sockets))
            return refresh.call_count

    def test_cleanup_after_late_configuration_error(self):
        self.assertEqual(self.run_fixture(dict(shared_cloud_enabled=True, shared_cloud_routes='[]',
            shared_cloud_token='x'*32, grok_discovery_token='y'*32),
            failure='Grok discovery requires the shared catalog and library'), 0)

    def test_transient_refresh_error_allows_worker_poll_and_shutdown(self):
        self.assertEqual(self.run_fixture(dict(shared_cloud_enabled=True, shared_cloud_routes='[]',
            shared_cloud_token='x'*32)), 1)


if __name__ == '__main__':
    main()
