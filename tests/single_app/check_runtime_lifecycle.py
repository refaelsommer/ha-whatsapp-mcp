"""Exercise real bound listeners without production workers, routes or credentials."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, ExitStack
from pathlib import Path
import json
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
import run
from runtime_lifecycle import RuntimeLifecycle
from services_provider import ServicesProvider


class RuntimeTests(TestCase):
    def test_standing_coordinator_is_scoped_to_writable_native_document_routes(self):
        from workers import Workers
        from worker_media import STANDING_MEDIA_KEY
        from drive_jobs import MAX_DOCUMENT_BYTES

        def provision(profiles, root, ref, uid, env):
            env['WHATSAPP_MCP_READ_ONLY'] = 'false' if profiles[ref].get('send_recipients') else 'true'

        with TemporaryDirectory() as tmp, patch('workers.os.chown'), patch('workers.provision', provision), \
                patch('workers.launch_media') as launch, patch('workers.subprocess.Popen') as native:
            legacy = dict(config={'fixture': 'original'}, drive={'fixture': 'unchanged'})
            profiles = {'person-a': dict(media=legacy, send_recipients=['1@g.us']),
                        'person-b': dict(send_recipients=['2@g.us']),
                        'person-c': {}, 'person-d': dict(send_recipients=['4@g.us'])}
            workers = Workers(Mock(), Path(tmp)/'workers', profiles=profiles)
            workers.standing_document_routes = {'person-a', 'person-b', 'person-c'}
            keys = set()
            for ref in ('person-a', 'person-b', 'person-b'):
                workers._start(ref)
                env = native.call_args.kwargs['env']
                key = env[STANDING_MEDIA_KEY]
                self.assertRegex(key, r'^[0-9a-f]{64}$')
                self.assertEqual(key, launch.call_args.kwargs['standing_key'])
                self.assertNotIn(key, keys)
                keys.add(key)
                profile = launch.call_args.args[3]
                if ref == 'person-a':
                    self.assertIs(profile, legacy)
                    self.assertEqual(env['HA_DOT_DRIVE_ENABLED'], 'true')
                else:
                    self.assertEqual(set(profile), {'config'})
                    self.assertEqual(env['HA_DOT_DRIVE_ENABLED'], 'false')
                    policy = profile['config']['policy']
                    self.assertEqual(policy['account'], ref)
                    self.assertEqual(policy['recipients'], [])
                    self.assertEqual(policy['max_file_bytes'], MAX_DOCUMENT_BYTES)
                    self.assertNotIn('media', profiles[ref])
            for ref in ('person-c', 'person-d'):
                self.assertIsNone(workers._start(ref).media)
                self.assertNotIn(STANDING_MEDIA_KEY, native.call_args.kwargs['env'])
            self.assertEqual(launch.call_count, 3)

    @patch('archive_client.paired_identity',return_value='123@s.whatsapp.net')
    def test_one_shared_context_coordinator_with_isolated_readers(self,identity):
        import json
        from account_inventory import stamp
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            services = ServicesProvider.create(root,root/'workers',{})
            ref = services.accounts.add('Fixture','generation')
            from automation_library import AutomationLibrary
            catalog = SimpleNamespace(library=AutomationLibrary(services.accounts,[ref]))
            services.bind_context_sync(catalog)
            self.assertIs(catalog.context_sync,services.accounts.context_sync)
            dot,grok = (SimpleNamespace(principals={},extra_principal=None) for _ in range(2))
            config = dict(managed=['dot'],reader_tokens=dict(dot='d'*48,grok='g'*48),
                          scopes=[dict(account=ref,generation_stamp=stamp(ref,'generation'),
                                       chat='123@s.whatsapp.net',scope='owner-self')])
            def bind():
                services.bind_context_readers(dict(context_service=json.dumps(config)),catalog,dot,grok)
            scope = config['scopes'][0]
            with patch.dict(scope,generation_stamp='stale'), self.assertRaisesRegex(ValueError,'generation'):
                bind()
            identity.assert_not_called()
            with patch.dict(scope,chat='456@s.whatsapp.net'), self.assertRaisesRegex(ValueError,'SELF'):
                bind()
            identity.return_value = None
            with self.assertRaisesRegex(ValueError,'SELF'):
                bind()
            self.assertFalse(dot.principals or grok.principals)
            identity.return_value = '123@s.whatsapp.net'
            bind()
            policy = catalog.context_sync.service.policy
            for bot,listener in [('dot',dot),('grok',grok)]:
                reader, = listener.principals.values()
                self.assertEqual(reader.bot,bot)
                self.assertIs(reader.service,catalog.context_sync.service)
                self.assertIs(reader.service.catalog,catalog)
                self.assertEqual({t['name'] for t in reader.list_tools()},
                                 {'context_db_preflight','context_db_ready','context_db_recall'})

            del scope['chat']
            config.update(dot_start_context=True,reader_tokens=dict(grok='g'*48))
            dot.principals.clear()
            grok.principals.clear()
            services.bind_context_readers(dict(context_service=json.dumps(config)),catalog,dot,grok)
            self.assertFalse(dot.principals)
            self.assertEqual(catalog.context_sync.service.policy,policy)
            self.assertEqual(catalog.context_sync.service.scopes,{(ref,'123@s.whatsapp.net'):'owner-self'})
            self.assertEqual(set(catalog.context_sync.service.deployments),{'grok'})

    def run_fixture(self, options, *, failure=None, hosted=False):
        with ExitStack() as stack:
            root = Path(stack.enter_context(TemporaryDirectory()))
            storage = root / 'workers'
            stop = Event()
            services = ServicesProvider.create(root, storage, options)
            if hosted:
                (root / 'grok-runtime.sha256').write_text('f'*64)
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
                return_value=SimpleNamespace(accounts=services.accounts, endpoints={}, invocation_providers={})))
            stack.enter_context(patch('drive_admin.listen'))
            threads = stack.enter_context(patch('runtime_lifecycle.Thread', wraps=Thread))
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
            if failure:
                threads.assert_not_called()
            if hosted:
                with closing(services.accounts.connect()) as db:
                    installed = db.execute("SELECT count(*) FROM sqlite_master WHERE name='member_routing_migrations'").fetchone()[0]
                    self.assertEqual(installed, int(not failure))
                if not failure:
                    targets = [call.kwargs['target'].__name__ for call in threads.call_args_list
                               if hasattr(call.kwargs['target'], '__name__')]
                    self.assertIn('notify', targets)
                    self.assertIn('publish', targets)
            return refresh.call_count

    def test_interrupted_legacy_registry_upgrade_rolls_back_and_can_be_reopened(self):
        from accounts import Accounts

        with TemporaryDirectory() as root:
            path = Path(root) / 'accounts.sqlite'
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('CREATE TABLE accounts (ref TEXT PRIMARY KEY, name TEXT NOT NULL, request_key TEXT UNIQUE NOT NULL)')
                db.execute("INSERT INTO accounts VALUES ('person-a', 'Original', 'generation')")
                db.execute('CREATE TABLE responder(id INTEGER PRIMARY KEY, mode TEXT NOT NULL, url TEXT NOT NULL, secret TEXT NOT NULL)')
                db.execute("INSERT INTO responder VALUES(1, 'dot', '', '')")
                before = db.execute('SELECT name,sql FROM sqlite_master ORDER BY name').fetchall()
            from registry_schema import install_assignments
            def interrupted(db):
                install_assignments(db)
                raise RuntimeError('interrupted upgrade')
            with patch('registry_schema.install_assignments', side_effect=interrupted):
                with self.assertRaisesRegex(RuntimeError, 'interrupted upgrade'):
                    Accounts(root)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute('SELECT name,sql FROM sqlite_master ORDER BY name').fetchall(), before)
            with ThreadPoolExecutor(max_workers=2) as pool:
                restored = list(pool.map(Accounts, (root, root)))
            for registry in restored:
                self.assertEqual(registry.list(), [('person-a', 'Original')])
                with closing(registry.connect()) as db:
                    self.assertEqual(db.execute('SELECT mode,accepted_id FROM responder').fetchone(), ('dot', ''))
                    self.assertEqual(db.execute('SELECT count(*) FROM assignment_sync').fetchone(), (2,))

    def test_shared_tunnel_restarts_with_bounded_backoff_and_resets_after_stability(self):
        from runtime_config import (TUNNEL_INITIAL_RETRY_SECONDS, TUNNEL_MAX_RETRY_SECONDS,
                                    PROCESS_STABLE_SECONDS, TUNNEL_UID)
        from tunnel import Tunnel
        options = dict(shared_tunnel_id='tunnel_' + 'a' * 32, shared_tunnel_runtime_key='k' * 32,
                       shared_cloud_token='b' * 32)
        for forwarded in (False, True):
            tunnel = Tunnel(dict(options, forward_client_authorization=forwarded))
            with patch('tunnel.time.monotonic', return_value=0) as clock, patch('tunnel.subprocess.Popen') as launch:
                launch.side_effect = OSError('fixture unavailable')
                delay = TUNNEL_INITIAL_RETRY_SECONDS
                while True:
                    before = launch.call_count
                    tunnel.reconcile()
                    self.assertEqual(launch.call_count, before + 1)
                    clock.return_value += delay - 0.1
                    tunnel.reconcile()
                    self.assertEqual(launch.call_count, before + 1)
                    clock.return_value += 0.1
                    if delay == TUNNEL_MAX_RETRY_SECONDS:
                        break
                    delay = min(delay * 2, TUNNEL_MAX_RETRY_SECONDS)
                child = Mock()
                child.poll.return_value = None
                launch.side_effect = None
                launch.return_value = child
                tunnel.reconcile()
                self.assertEqual(tunnel.status(), 'Tunnel client running')
                argv, = launch.call_args.args
                arguments = launch.call_args.kwargs
                self.assertEqual((arguments['user'], arguments['group']), (TUNNEL_UID, TUNNEL_UID))
                self.assertEqual('--mcp.extra-headers' in argv, not forwarded)
                self.assertEqual('MCP_UPSTREAM_AUTHORIZATION' in arguments['env'], not forwarded)
                self.assertNotIn(options['shared_cloud_token'], ' '.join(argv))
                clock.return_value += PROCESS_STABLE_SECONDS
                tunnel.reconcile()
                child.poll.return_value = 1
                tunnel.reconcile()
                self.assertEqual(tunnel.status(), 'Tunnel client restarting')
                before = launch.call_count
                clock.return_value += TUNNEL_INITIAL_RETRY_SECONDS
                child.poll.return_value = None
                tunnel.reconcile()
                self.assertEqual(launch.call_count, before + 1)
                tunnel.close()
                child.terminate.assert_called_once()
                child.wait.assert_called_once()

    def test_dead_media_child_cannot_stall_recovery_of_its_account(self):
        from accounts import Accounts
        from runtime_config import PROCESS_SHUTDOWN_SECONDS
        from workers import Worker, Workers

        with TemporaryDirectory() as directory:
            root = Path(directory)
            accounts = Accounts(root / 'registry')
            ref = accounts.add('First', 'first')
            peer = accounts.add('Second', 'second')
            workers = Workers(accounts, root / 'workers')
            child = Mock()
            child.poll.return_value = None
            media = Mock()
            media.poll.return_value = 1
            healthy = Mock()
            healthy.poll.return_value = None
            workers.running[ref] = Worker(child, 'first', 0, 0, media)
            workers.running[peer] = Worker(healthy, 'second', 0, 0)
            with patch('workers.time.monotonic', return_value=100) as clock:
                workers.reconcile()
                workers.reconcile()
                child.terminate.assert_called_once_with()
                child.kill.assert_not_called()
                clock.return_value += PROCESS_SHUTDOWN_SECONDS
                workers.reconcile()
                child.kill.assert_called_once_with()
                child.poll.return_value = -9
                workers.reconcile()
            self.assertNotIn(ref, workers.running)
            self.assertIn(ref, workers.retry_at)
            self.assertIs(workers.running[peer].process, healthy)
            healthy.terminate.assert_not_called()
            healthy.kill.assert_not_called()

    def test_native_exit_drains_media_without_delaying_another_accounts_start(self):
        from accounts import Accounts
        from runtime_config import MEDIA_DRAIN_SECONDS
        from workers import Worker, Workers

        for exits_gracefully in (True, False):
            with self.subTest(graceful=exits_gracefully), TemporaryDirectory() as directory:
                root = Path(directory)
                accounts = Accounts(root / 'registry')
                ref = accounts.add('First', 'first')
                peer = accounts.add('Second', 'second')
                workers = Workers(accounts, root / 'workers')
                native, media, peer_native = Mock(), Mock(), Mock()
                native.poll.return_value = 1
                media.poll.return_value = peer_native.poll.return_value = None
                media.wait.side_effect = AssertionError('media drain blocked the supervisor poll')
                workers.running[ref] = Worker(native, 'fixture', 0, 0, media)
                with patch('workers.time.monotonic', return_value=100) as clock, \
                     patch.object(workers, '_start', return_value=Worker(peer_native, 'peer', 0, 100)) as start:
                    workers.reconcile()
                    start.assert_called_once_with(peer)
                    clock.return_value += MEDIA_DRAIN_SECONDS - 1
                    workers.reconcile()
                    media.terminate.assert_called_once_with()
                    media.kill.assert_not_called()
                    self.assertIn(ref, workers.running)
                    if not exits_gracefully:
                        clock.return_value += 1
                        workers.reconcile()
                        media.kill.assert_called_once_with()
                    media.poll.return_value = 0 if exits_gracefully else -9
                    workers.reconcile()
                    start.assert_called_once_with(peer)
                    self.assertNotIn(ref, workers.running)
                    self.assertIn(ref, workers.retry_at)
                    peer_native.terminate.assert_not_called()

    def test_active_account_write_fences_removal_while_a_peer_starts(self):
        from accounts import Accounts
        from workers import Worker, Workers

        with TemporaryDirectory() as directory:
            root = Path(directory)
            registry = Accounts(root / 'registry')
            ref = registry.add('First', 'first')
            peer = registry.add('Second', 'second')
            workers = Workers(registry, root / 'workers')
            first_child, peer_child = Mock(), Mock()
            first_child.poll.return_value = peer_child.poll.return_value = None
            workers.running[ref] = Worker(first_child, 'first', 0, 0)
            removing = Event()

            def remove_account():
                removing.set()
                workers.remove(ref, 'first', unpaired=False)

            with patch.object(workers, '_start', return_value=Worker(peer_child, 'peer', 0, 0)) as start, \
                 ThreadPoolExecutor(max_workers=2) as pool:
                with workers.account_locks[ref]:
                    removal = pool.submit(remove_account)
                    self.assertTrue(removing.wait(2))
                    pool.submit(workers.reconcile).result(timeout=2)
                    start.assert_called_once_with(peer)
                    self.assertFalse(removal.done())
                    self.assertEqual(registry.generation(ref), 'first')
                    first_child.terminate.assert_not_called()
                removal.result(timeout=2)
            self.assertIsNone(registry.generation(ref))
            first_child.terminate.assert_called_once_with()
            self.assertIs(workers.running[peer].process, peer_child)

    def test_name_edits_refresh_only_changed_worker_and_verifier(self):
        from accounts import Accounts
        from signal_lists import SignalLists
        from workers import Workers

        with TemporaryDirectory() as directory:
            root = Path(directory)
            registry = Accounts(root / 'registry')
            ref = registry.add('First', 'first')
            peer = registry.add('Other', 'second')
            profiles = {key: dict(signal=dict(invocation_names='Assistant', watches={}))
                        for key in (ref, peer)}
            lists = SignalLists(registry, profiles)
            workers = Workers(registry, root / 'workers', profiles=profiles)
            catalog = SimpleNamespace(endpoints={}, routes={}, invocation_providers={})

            def refresh():
                run.refresh_invocation_names(workers, [{'ref': ref}], profiles, catalog, None, lists)

            def build(*args):
                current = workers.profiles[ref]['signal']['invocation_names']
                return SimpleNamespace(endpoints={ref: current}, routes={}, invocation_providers={})

            with patch.object(workers, 'stop_for_policy_reload') as stop, \
                 patch.object(run, 'configured_catalog', side_effect=build) as rebuild:
                refresh()
                stop.assert_not_called()
                lists.edit(ref, 'first', 'names', 'עוזר', True)
                refresh()
                refresh()
                stop.assert_called_once_with(ref)
                self.assertEqual(catalog.endpoints[ref], 'Assistant,עוזר')
                lists.edit(ref, 'first', 'names', 'עוזר', False)
                rebuild.side_effect = ValueError('temporary failure')
                with self.assertRaises(ValueError):
                    refresh()
                self.assertEqual(workers.profiles[ref]['signal']['invocation_names'], 'Assistant,עוזר')
                rebuild.side_effect = build
                refresh()
                self.assertEqual(catalog.endpoints[ref], 'Assistant')
                self.assertEqual([c.args for c in stop.call_args_list], [(ref,)] * 3)

    def test_bad_worker_policy_does_not_stop_healthy_peers(self):
        from workers import Workers
        with TemporaryDirectory() as directory:
            accounts = SimpleNamespace(worker_inventory=lambda:[('person-a',False),('person-b',False)])
            workers = Workers(accounts,directory)
            peer = object()
            with patch.object(workers,'_start',side_effect=[ValueError('private fixture'),peer]), self.assertLogs() as log:
                workers.reconcile()
            self.assertNotIn('private fixture',str(log.output))
            self.assertEqual(workers.running,{'person-b':peer})
            self.assertIn('person-a',workers.retry_at)

    def test_policy_refresh_rechecks_grants_after_a_write_releases_its_slot(self):
        from accounts import Accounts
        from workers import Workers

        with TemporaryDirectory() as directory:
            root = Path(directory)
            registry = Accounts(root / 'registry')
            ref = registry.add('First', 'first')
            approvals = SimpleNamespace(write_bindings={ref: {}})
            workers = Workers(registry, root / 'workers', approvals=approvals)
            observed = Event()

            def read_grants(*_):
                if observed.is_set():
                    return {}  # Dashboard revoked the grant during the write.
                observed.set()
                return {'fixture-chat': 'fixture-alias'}

            with patch('chat_permissions.invocation_write_bindings', side_effect=read_grants) as reads, \
                 patch.object(workers, 'stop_for_policy_reload') as stop, \
                 ThreadPoolExecutor(max_workers=1) as pool:
                with workers.account_locks[ref]:
                    refresh = pool.submit(run.refresh_write_routes, registry, workers,
                        [{'ref': ref}], {ref: {}}, None, None, None)
                    self.assertTrue(observed.wait(2))
                    self.assertFalse(refresh.done())
                refresh.result(timeout=2)
                self.assertEqual(reads.call_count, 2)
                stop.assert_not_called()
            self.assertEqual(approvals.write_bindings[ref], {})

    def test_media_startup_deadline_covers_stalled_profile_and_partial_reply(self):
        import os
        from worker_media import launch

        # Both stalled children eventually report ready. A timeout must reap the
        # child rather than accept that late success or freeze account polling.
        cases = {
            'blocked-profile': "time.sleep(0.8); sys.stdin.read(); print('ready', flush=True)",
            'partial-reply': "sys.stdin.read(); print('re', end='', flush=True); time.sleep(0.8); print('ady', flush=True)",
        }
        spawn = subprocess.Popen
        for name, code in cases.items():
            with self.subTest(name=name), TemporaryDirectory() as directory:
                children = []
                def fixture(argv, **options):
                    child = spawn([sys.executable, '-c', 'import sys,time; ' + code],
                                  stdin=options['stdin'], stdout=options['stdout'], stderr=subprocess.DEVNULL)
                    children.append(child)
                    return child
                with patch('worker_media.subprocess.Popen', side_effect=fixture), patch('worker_media.os.fchown'), \
                     patch('worker_media.MEDIA_STARTUP_SECONDS', 0.25):
                    with self.assertRaises(OSError):
                        launch(Path(directory), 'person-a', os.getuid(), {'sample': 'a' * (2 * 1024 * 1024)})
                self.assertIsNotNone(children[0].returncode)

    def test_close_gives_all_media_workers_a_shared_drain_interval(self):
        from accounts import Accounts
        from workers import Worker, Workers

        with TemporaryDirectory() as directory:
            root = Path(directory)
            workers = Workers(Accounts(root / 'registry'), root / 'workers')
            native = [Mock(), Mock()]
            media = [Mock(), Mock()]
            order = []
            for index, ref in enumerate(('person-a', 'person-b')):
                for kind, child in [('native', native[index]), ('media', media[index])]:
                    child.poll.return_value = None
                    child.terminate.side_effect = lambda k=kind, i=index: order.append(('stop', k, i))
                    child.wait.side_effect = lambda *args, k=kind, i=index, **kw: order.append(('wait', k, i))
                workers.running[ref] = Worker(native[index], 'fixture', 0, 0, media[index])
            workers.close()
            self.assertEqual(order, [
                ('stop', 'media', 0), ('stop', 'media', 1), ('wait', 'media', 0), ('wait', 'media', 1),
                ('stop', 'native', 0), ('stop', 'native', 1), ('wait', 'native', 0), ('wait', 'native', 1),
            ])
            self.assertFalse(workers.running)

    def test_recovery_reaps_retiring_slot_before_cleaning_files_and_retries_busy_commit(self):
        from accounts import Accounts
        from workers import Worker, Workers

        with TemporaryDirectory() as directory, ExitStack() as children:
            root = Path(directory)
            registry = Accounts(root / 'registry')
            ref = registry.add('Retiring', 'retired-generation')
            peer = registry.add('Peer', 'peer-generation')
            workers = Workers(registry, root / 'workers')

            def process():
                child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
                children.callback(child.wait)
                children.callback(child.kill)
                return child

            native, media, other = process(), process(), process()
            workers.running[ref] = Worker(native, 'fixture', 0, 0, media)
            workers.running[peer] = Worker(other, 'peer', 0, 0)
            publisher = workers.publishers[ref] = Mock()
            publisher.thread.is_alive.return_value = False
            for slot in (ref, peer):
                folder = workers.storage / slot
                folder.mkdir()
                (folder / 'state').touch()
            registry.begin_delete(ref, 'retired-generation')

            import shutil
            remove = shutil.rmtree

            def checked_remove(path):
                self.assertIsNotNone(native.poll())
                self.assertIsNotNone(media.poll())
                publisher.close.assert_called_once()
                remove(path)

            with closing(registry.connect()) as writer, patch('workers.shutil.rmtree', side_effect=checked_remove):
                writer.execute('BEGIN IMMEDIATE')
                with patch.object(registry, 'connect', lambda: sqlite3.connect(registry.database, timeout=0)):
                    workers.reconcile()
                self.assertEqual(registry.deleting(), {ref})
                self.assertNotIn(ref, workers.running)
                self.assertFalse((workers.storage / ref).exists())

            workers.reconcile()
            self.assertIsNone(registry.generation(ref))
            self.assertIsNone(other.poll())
            self.assertTrue((workers.storage / peer / 'state').exists())
            self.assertEqual(registry.add('Replacement', 'next-generation'), ref)

    def test_removal_preserves_intent_and_files_while_publisher_drains(self):
        from accounts import Accounts
        from workers import Workers

        with TemporaryDirectory() as directory:
            root = Path(directory)
            registry = Accounts(root / 'registry')
            ref = registry.add('Retiring', 'generation')
            workers = Workers(registry, root / 'workers')
            folder = workers.storage / ref
            folder.mkdir()
            (folder / 'state').touch()
            publisher = workers.publishers[ref] = Mock()
            publisher.thread.is_alive.side_effect = [True, False]
            with self.assertRaisesRegex(OSError, 'publisher'):
                workers.remove(ref, 'generation', unpaired=False)
            self.assertEqual(registry.deleting(), {ref})
            self.assertTrue((folder / 'state').is_file())
            self.assertIs(workers.publishers[ref], publisher)
            with patch.object(registry, 'finish_delete', side_effect=sqlite3.OperationalError('missing table')):
                with self.assertRaisesRegex(sqlite3.OperationalError, 'missing table'):
                    workers.reconcile()
            workers.reconcile()
            self.assertIsNone(registry.generation(ref))
            self.assertFalse(folder.exists())
            self.assertNotIn(ref, workers.publishers)

    def test_unresponsive_worker_is_reaped_before_policy_reload_or_account_removal(self):
        from accounts import Accounts
        from workers import Worker, Workers

        for operation in ('reload', 'remove'):
            with self.subTest(operation=operation), TemporaryDirectory() as directory:
                root = Path(directory)
                registry = Accounts(root / 'registry')
                ref = registry.add('Fixture', 'generation')
                workers = Workers(registry, root / 'workers')
                child = Mock()
                child.poll.return_value = None
                child.wait.side_effect = [subprocess.TimeoutExpired('worker', 1), -9]
                workers.running[ref] = Worker(child, 'fixture', 0, 0)
                if operation == 'reload':
                    workers.stop_for_policy_reload(ref)
                    self.assertEqual(registry.generation(ref), 'generation')
                else:
                    workers.remove(ref, 'generation', unpaired=False)
                    self.assertFalse(registry.list())
                child.terminate.assert_called_once_with()
                child.kill.assert_called_once_with()
                self.assertNotIn(ref, workers.running)

    def test_member_runtime_preserves_execution_modes_and_restricted_discovery(self):
        from member_runtime import configure_member_runtime
        from member_responder import MemberResponder
        with TemporaryDirectory() as directory:
            root = Path(directory)
            services = ServicesProvider.create(root, root / 'workers', {})
            def configure(options):
                cloud = SimpleNamespace(catalog=object(), principals={})
                result = configure_member_runtime(root, options, services, cloud)
                return result, cloud
            empty, _ = configure({})
            self.assertFalse(empty.wake_bots)
            self.assertFalse(empty.review_configured)
            (root / 'grok-runtime.sha256').write_text('f' * 64)
            hosted, _ = configure({})
            self.assertEqual(hosted.wake_bots, {'grok'})
            self.assertIsInstance(hosted.hosted, MemberResponder)
            self.assertFalse(hosted.discovery_principals)
            self.assertIsNone(hosted.local_run)
            options = dict(member_xai_key='fixture', member_xai_model='fixture')
            model, _ = configure(options)
            self.assertIsNone(model.hosted)
            self.assertIsNotNone(model.local_run)
            self.assertEqual(model.wake_bots, {'grok'})
            self.assertTrue(model.review_configured)
            selected, _ = configure(dict(options, member_grok_webhook_grant='prior-fixture-grant'))
            self.assertIsNone(selected.local_run)
            self.assertIsInstance(selected.hosted, MemberResponder)

            credentials = {'dot': 'd' * 40, 'grok': 'g' * 40}
            restricted, cloud = configure(dict(member_responder_credentials=json.dumps(credentials)))
            self.assertEqual(restricted.wake_bots, {'grok', 'dot'})
            self.assertIsNone(restricted.hosted)
            self.assertIsNone(restricted.local_run)
            self.assertFalse(restricted.review_configured)
            principal = ('Bearer ' + credentials['grok']).encode()
            self.assertEqual(set(restricted.discovery_principals), {principal})
            self.assertIs(restricted.discovery_principals[principal], cloud.principals[principal])
            self.assertIsInstance(cloud.principals[principal], MemberResponder)
            self.assertNotIn(credentials['grok'], repr(restricted))

    def test_cleanup_after_late_configuration_error(self):
        self.assertEqual(self.run_fixture(dict(shared_cloud_enabled=True, shared_cloud_routes='[]',
            shared_cloud_token='x'*32, grok_discovery_token='y'*32),
            failure='Grok discovery requires the shared catalog and library'), 0)

    def test_late_credential_error_never_activates_configured_monitors(self):
        self.assertEqual(self.run_fixture(dict(shared_cloud_enabled=True, shared_cloud_routes='[]',
            automation_library_enabled=True, shared_cloud_token='x'*32, grok_discovery_token='x'*32),
            failure='Grok discovery requires an independent credential', hosted=True), 0)

    def test_valid_configuration_starts_member_routing_and_assignment_monitor(self):
        self.assertEqual(self.run_fixture(dict(shared_cloud_enabled=True, shared_cloud_routes='[]',
            automation_library_enabled=True, shared_cloud_token='x'*32), hosted=True), 1)

    def test_transient_refresh_error_allows_worker_poll_and_shutdown(self):
        self.assertEqual(self.run_fixture(dict(shared_cloud_enabled=True, shared_cloud_routes='[]',
            shared_cloud_token='x'*32)), 1)


if __name__ == '__main__':
    main()
