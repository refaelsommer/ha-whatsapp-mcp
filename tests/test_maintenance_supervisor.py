import json
import os
from pathlib import Path
import subprocess
import signal
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'candidates'))
from maintenance_supervisor import MaintenanceChild
from maintenance_daemon import component_roles
from cloud_maintenance_provision import initialize
from cloud_maintenance_gate import MaintenanceGate,MaintenanceError
from cloud_maintenance_config import load_participants


class MaintenanceSupervisorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='mcs-',dir='/tmp');self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.spawn=subprocess.Popen
        self.processes=[]
        def cleanup():
            for process in self.processes:
                if process.poll() is None:process.kill()
                process.wait(timeout=5)
        self.addCleanup(cleanup)

    def launcher(self,directory,fixture=None):
        def spawn(command,**kwargs):
            self.assertEqual(command[:4],['su-exec','65532:65532','python3','/maintenance_daemon.py'])
            self.assertEqual(set(kwargs['env']),{'PATH','PYTHONUNBUFFERED'})
            self.assertNotIn('TOKEN',str(kwargs['env']))
            kwargs['env']['PYTHONPATH']=str(ROOT/'scripts')
            actual=([sys.executable,str(ROOT/'candidates/maintenance_daemon.py'),*command[4:],
                '--directory',str(directory)] if fixture is None else [sys.executable,'-c',fixture])
            process=self.spawn(actual,**kwargs);self.processes.append(process);return process
        return spawn

    def test_actual_readiness_and_orderly_stop_preserve_held_gate_for_both(self):
        for account in ('person-a','person-b'):
            directory=self.root/account
            initialize(directory,account,component_roles(cloud=True))
            with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
                child=MaintenanceChild(account,65532,65532,cloud=True)
            child.check()
            client=load_participants(directory/'legacy',account,('original',))['original']
            with self.assertRaises(MaintenanceError):client.admit('held','original_call')
            child.request_drain();child.confirm_workers_stopped();child.confirm_workers_stopped()
            self.assertTrue(child.stop());self.assertTrue(child.stop())
            with self.assertRaises(MaintenanceError):child.check()
            gate=MaintenanceGate(directory/'gate',account)
            self.assertEqual(gate.status()['phase'],'held');gate.close()

    def test_opt_in_reviewed_restart_reservation_over_actual_parent_pipe(self):
        for account in ('person-a','person-b','gateway'):
            directory=self.root/account;gateway=account=='gateway'
            initialize(directory,account,component_roles(gateway=gateway))
            with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
                child=MaintenanceChild(account,65532,65532,gateway=gateway,reviewed_restart=True)
            with self.assertRaises(MaintenanceError):child.prepare_reviewed_restart('initial_setup','a'*64)
            child.request_drain();child.confirm_workers_stopped();child.hold_stopped_runtime()
            cycle=child.inspect_held_cycle()
            self.assertEqual(cycle,'initial_setup')
            self.assertEqual(child.inspect_held_cycle(),cycle)
            child.prepare_reviewed_restart(cycle,'a'*64)
            self.assertFalse(child._held_confirmed)
            with self.assertRaises(MaintenanceError):child.prepare_reviewed_restart('initial_setup','a'*64)
            if not gateway:
                client=load_participants(directory/'legacy',account,('original',))['original']
                client.admit('synthetic','original_call');client.finish('synthetic')
            child.request_drain();child.confirm_workers_stopped();child.hold_stopped_runtime()
            self.assertNotEqual(child.inspect_held_cycle(),cycle)
            self.assertTrue(child.stop())
            gate=MaintenanceGate(directory/'gate',account)
            self.assertEqual((gate.status()['phase'],gate.status()['unknown'],gate.status()['active']),('held',0,0))
            self.assertEqual(gate.db.execute('SELECT count(*) FROM supervision_runs').fetchone()[0],2)
            gate.close()

    def test_resume_handler_uses_owned_controller_and_never_replays_reservation(self):
        from unittest.mock import Mock
        for account in ('person-a','person-b','gateway'):
            for lost_ack in (False,True):
                with self.subTest(account=account,lost_ack=lost_ack):
                    directory=self.root/(account+str(lost_ack));gateway=account=='gateway'
                    initialize(directory,account,component_roles(gateway=gateway))
                    with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
                        child=MaintenanceChild(account,65532,65532,gateway=gateway,reviewed_restart=True)
                    child.request_drain();child.confirm_workers_stopped();child.hold_stopped_runtime()
                    authorize=Mock(return_value=True)
                    handler=child.resume_requests('a'*64,'b'*64,'t'*32,'o'*32,authorize)
                    body=dict(operation='resume',nonce='0'*32,account=account,profile_digest='a'*64,
                        runtime_id='b'*64,maintenance_id='initial_setup',evidence_digest='c'*64,
                        approval_id='approval',plan_fingerprint='d'*64,request_id='request')
                    raw=json.dumps(body).encode()
                    original=child._ready
                    def ack(*args):
                        original(*args)
                        if lost_ack:raise MaintenanceError('Synthetic lost reservation acknowledgement')
                    with patch.object(child,'_ready',side_effect=ack):result=handler.call('t'*32,raw)
                    self.assertEqual(result['phase'],'unknown' if lost_ack else 'reserved')
                    self.assertFalse(result['workers_started'])
                    with patch.object(child,'_input') as send:
                        self.assertEqual(handler.call('t'*32,raw),result)
                        status=handler.call('t'*32,json.dumps(dict(body,operation='status')).encode())
                        self.assertEqual(status,result);send.assert_not_called()
                    authorize.assert_called_once()
                    handler.close()
                    with self.assertRaises(ValueError):handler.call('t'*32,raw)
                    if not lost_ack:
                        child.request_drain();child.confirm_workers_stopped();child.hold_stopped_runtime()
                    self.assertEqual(child.stop(),not lost_ack)
                    gate=MaintenanceGate(directory/'gate',account)
                    try:
                        self.assertEqual(gate.db.execute('SELECT count(*) FROM supervision_runs').fetchone()[0],2)
                        self.assertEqual(gate.status()['unknown'],1 if lost_ack else 0)
                    finally:gate.close()

    def test_reserved_worker_start_is_single_attempt_and_retains_partial_failure(self):
        from managed_runtime import RestartedWorkers,finish_managed_children
        from unittest.mock import Mock
        for account in ('person-a','person-b','gateway'):
            for failure in (False,True):
                with self.subTest(account=account,failure=failure):
                    directory=self.root/(account+str(failure));gateway=account=='gateway'
                    initialize(directory,account,component_roles(gateway=gateway))
                    with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
                        child=MaintenanceChild(account,65532,65532,gateway=gateway,reviewed_restart=True)
                    publisher=Mock();publisher.stop.return_value=True
                    media=Mock();media.stop.return_value=True
                    if failure:media.check.side_effect=RuntimeError('Synthetic partial startup')
                    def backend():
                        process=self.spawn([sys.executable,'-c',
                            "import signal,time;signal.signal(signal.SIGTERM,lambda *_:exit(0));print('ready',flush=True);time.sleep(60)"],stdout=subprocess.PIPE)
                        self.processes.append(process);self.addCleanup(process.stdout.close)
                        import select
                        self.assertTrue(select.select([process.stdout],[],[],5)[0])
                        self.assertEqual(process.stdout.readline(),b'ready\n')
                        return process
                    create=Mock(side_effect=backend)
                    workers=RestartedWorkers(child,create,publisher_factory=lambda:publisher,media_factory=lambda:media)
                    with self.assertRaises(MaintenanceError):workers.start()
                    create.assert_not_called()
                    child.request_drain();child.confirm_workers_stopped();child.hold_stopped_runtime()
                    child.prepare_reviewed_restart(child.inspect_held_cycle(),'a'*64)
                    if failure:
                        with self.assertRaises(MaintenanceError):workers.start()
                        self.assertTrue(workers.failed);create.assert_not_called()
                        publisher.stop.assert_called_once();media.stop.assert_called_once()
                    else:
                        self.assertIs(workers.start(),workers);self.assertFalse(workers.failed)
                        create.assert_called_once();self.assertIsNone(workers.backend.poll())
                    with self.assertRaises(MaintenanceError):workers.start()
                    other=RestartedWorkers(child,create)
                    with self.assertRaises(MaintenanceError):other.start()
                    if failure:
                        with self.assertRaises(MaintenanceError):
                            finish_managed_children(child,None,None,None,None,restarted_workers=workers)
                    else:finish_managed_children(child,None,None,None,None,restarted_workers=workers)
                    gate=MaintenanceGate(directory/'gate',account)
                    try:self.assertEqual(gate.status()['unknown'],1 if failure else 0)
                    finally:gate.close()

    def test_managed_loop_adopts_replacement_and_cleanup_owns_new_process(self):
        from managed_runtime import RestartedWorkers,wait_managed_backend,finish_managed_children
        from unittest.mock import Mock
        import threading
        import select
        for account in ('person-a','person-b','gateway'):
            for stop_before_start in (False,True):
                with self.subTest(account=account,stop_before_start=stop_before_start):
                    directory=self.root/(account+str(stop_before_start));gateway=account=='gateway'
                    initialize(directory,account,component_roles(gateway=gateway))
                    with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
                        child=MaintenanceChild(account,65532,65532,gateway=gateway,reviewed_restart=True)
                    def backend():
                        process=self.spawn([sys.executable,'-c',
                            "import signal,time;signal.signal(signal.SIGTERM,lambda *_:exit(0));print('ready',flush=True);time.sleep(60)"],stdout=subprocess.PIPE)
                        self.processes.append(process);self.addCleanup(process.stdout.close)
                        self.assertTrue(select.select([process.stdout],[],[],5)[0]);self.assertEqual(process.stdout.readline(),b'ready\n')
                        return process
                    old=backend();create=Mock(side_effect=backend)
                    stop=threading.Event();standby=threading.Event();standby.set()
                    observation=Mock();resume=Mock();owner=Mock();new_publisher=Mock()
                    new_publisher.stop.return_value=True
                    checks=[0];reserved=[False]
                    def new_check():
                        checks[0]+=1
                        if checks[0]==2:stop.set()
                    new_publisher.check.side_effect=new_check
                    workers=RestartedWorkers(child,create,publisher_factory=lambda:new_publisher)
                    def inspect():
                        if child._held_confirmed and not reserved[0]:
                            child.prepare_reviewed_restart(child.inspect_held_cycle(),'a'*64)
                            reserved[0]=True
                            if stop_before_start:stop.set()
                    observation.check.side_effect=inspect
                    code=wait_managed_backend(old,child,None,stop,observation=observation,
                        standby_requested=standby,resume_service=resume,restarted_workers=workers)
                    self.assertEqual(code,0);self.assertEqual(old.returncode,0)
                    if stop_before_start:create.assert_not_called()
                    else:
                        create.assert_called_once();self.assertIsNone(workers.backend.poll())
                        self.assertEqual(checks[0],2)
                    finish_managed_children(child,None,None,old,owner,observation=observation,
                        resume_service=resume,restarted_workers=workers)
                    owner.close.assert_called_once();resume.close.assert_called_once()
                    if not stop_before_start:
                        self.assertEqual(workers.backend.returncode,0);new_publisher.stop.assert_called_once()
                    gate=MaintenanceGate(directory/'gate',account)
                    try:
                        self.assertEqual(gate.status()['unknown'],0)
                        self.assertEqual(gate.db.execute('SELECT count(*) FROM supervision_runs').fetchone()[0],2)
                    finally:gate.close()

    def test_reserved_worker_start_expires_and_drain_invalidates_it(self):
        for expired in (False,True):
            directory=self.root/str(expired);initialize(directory,'gateway',{})
            with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
                child=MaintenanceChild('gateway',65532,65532,gateway=True,reviewed_restart=True)
            child.request_drain();child.confirm_workers_stopped();child.hold_stopped_runtime()
            child.prepare_reviewed_restart(child.inspect_held_cycle(),'a'*64)
            if expired:
                with patch('maintenance_supervisor.time.monotonic',return_value=1e30):
                    with self.assertRaises(MaintenanceError):child.consume_reserved_start()
            child.request_drain()
            with self.assertRaises(MaintenanceError):child.consume_reserved_start()
            child.confirm_workers_stopped();self.assertTrue(child.stop())

    def test_reviewed_restart_is_disabled_by_default(self):
        directory=self.root/'disabled';initialize(directory,'gateway',{})
        with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
            child=MaintenanceChild('gateway',65532,65532,gateway=True)
        child.request_drain();child.confirm_workers_stopped();child.hold_stopped_runtime()
        with self.assertRaises(MaintenanceError):child.inspect_held_cycle()
        with self.assertRaises(MaintenanceError):child.prepare_reviewed_restart('initial_setup','a'*64)
        with self.assertRaises(MaintenanceError):child.resume_requests('a'*64,'b'*64,'t'*32,'o'*32,lambda _:True)
        self.assertTrue(child.stop())

    def test_lost_restart_acknowledgement_denies_replay_and_keeps_unknown_runtime(self):
        directory=self.root/'uncertain';initialize(directory,'gateway',{})
        with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
            child=MaintenanceChild('gateway',65532,65532,gateway=True,reviewed_restart=True)
        child.request_drain();child.confirm_workers_stopped();child.hold_stopped_runtime()
        original=child._ready
        def lose_ack(*args):
            original(*args)  # Real daemon committed the reservation.
            raise MaintenanceError('Synthetic lost acknowledgement')
        with patch.object(child,'_ready',side_effect=lose_ack):
            with self.assertRaises(MaintenanceError):child.prepare_reviewed_restart('initial_setup','a'*64)
        self.assertTrue(child._restart_uncertain)
        with self.assertRaises(MaintenanceError):child.consume_reserved_start()
        with patch.object(child,'_input') as send:
            for action in (lambda:child.prepare_reviewed_restart('initial_setup','a'*64),
                           child.request_drain,child.confirm_workers_stopped,child.hold_stopped_runtime):
                with self.assertRaises(MaintenanceError):action()
            send.assert_not_called()
        self.assertFalse(child.stop())
        gate=MaintenanceGate(directory/'gate','gateway')
        self.assertEqual((gate.status()['phase'],gate.status()['unknown']),('draining',1))
        self.assertEqual(gate.db.execute('SELECT count(*) FROM supervision_runs').fetchone()[0],2)
        gate.close()

    def test_lost_cycle_response_blocks_control_without_releasing(self):
        directory=self.root/'cycle-uncertain';initialize(directory,'gateway',{})
        with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
            child=MaintenanceChild('gateway',65532,65532,gateway=True,reviewed_restart=True)
        child.request_drain();child.confirm_workers_stopped();child.hold_stopped_runtime()
        original=child._response_line
        def lose_response(*args):
            original(*args)
            raise MaintenanceError('Synthetic lost cycle response')
        with patch.object(child,'_response_line',side_effect=lose_response):
            with self.assertRaises(MaintenanceError):child.inspect_held_cycle()
        with patch.object(child,'_input') as send:
            with self.assertRaises(MaintenanceError):child.inspect_held_cycle()
            with self.assertRaises(MaintenanceError):child.prepare_reviewed_restart('initial_setup','a'*64)
            send.assert_not_called()
        self.assertTrue(child.stop())
        gate=MaintenanceGate(directory/'gate','gateway')
        self.assertEqual((gate.status()['phase'],gate.status()['unknown']),('held',0))
        gate.close()

    def test_gateway_lifecycle_only_actual_process_and_unknown_exit(self):
        for confirmed in (True,False):
            directory=self.root/('gateway-clean' if confirmed else 'gateway-uncertain')
            initialize(directory,'gateway',component_roles(gateway=True))
            with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
                child=MaintenanceChild('gateway',65532,65532,gateway=True)
            child.check()
            self.assertFalse(list(directory.rglob('participants.json')))
            self.assertFalse(list(directory.rglob('controller.sock')))
            child.request_drain()
            if confirmed:child.confirm_workers_stopped()
            self.assertEqual(child.stop(),confirmed)
            gate=MaintenanceGate(directory/'gate','gateway')
            self.assertEqual(gate.status()['unknown'],0 if confirmed else 1)
            # Fresh initialization was already held; unknown work still blocks reuse.
            self.assertEqual(gate.status()['phase'],'held')
            gate.close()

    def test_gateway_profile_rejects_account_capabilities_before_spawn(self):
        with patch('maintenance_supervisor.subprocess.Popen') as spawn:
            for options in ({'account':'person-a','gateway':True},
                            {'account':'gateway','gateway':True,'cloud':True},
                            {'account':'gateway','gateway':1}):
                with self.assertRaises(MaintenanceError):MaintenanceChild(uid=65532,gid=65532,**options)
            spawn.assert_not_called()

    def test_missing_state_fails_start_and_reaps_child_without_fallback(self):
        directory=self.root/'missing'
        with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)) as spawn:
            with self.assertRaises(MaintenanceError):MaintenanceChild('person-a',65532,65532)
        self.assertEqual(spawn.call_count,1);self.assertIsNotNone(self.processes[-1].poll())
        self.assertFalse(directory.exists())

    def test_partial_wrong_and_absent_readiness_have_bounded_failure_and_reap(self):
        fixtures=["import time; print('maintenance_',end='',flush=True); time.sleep(10)",
                  "import time; print('unexpected',flush=True); time.sleep(10)",
                  "import time; time.sleep(10)"]
        for fixture in fixtures:
            with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(self.root,fixture)) as spawn:
                with self.assertRaises(MaintenanceError):MaintenanceChild('person-a',65532,65532,startup_timeout=.1)
            self.assertEqual(spawn.call_count,1);self.assertIsNotNone(self.processes[-1].poll())

    def test_unexpected_exit_is_detected_and_never_restarted(self):
        directory=self.root/'state';initialize(directory,'person-a',component_roles())
        with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)) as spawn:
            child=MaintenanceChild('person-a',65532,65532)
            child.process.kill();child.process.wait(timeout=5)
            with self.assertRaises(MaintenanceError):child.check()
            self.assertFalse(child.stop());self.assertFalse(child.stop())
            self.assertEqual(spawn.call_count,1)

    def test_forced_exit_is_not_clean_and_unfinished_ticket_becomes_unknown(self):
        directory=self.root/'active';initialize(directory,'person-a',component_roles())
        gate=MaintenanceGate(directory/'gate','person-a');gate.release_after_review('initial_setup','a'*64);gate.close()
        with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
            child=MaintenanceChild('person-a',65532,65532)
        client=load_participants(directory/'legacy','person-a',('original',))['original']
        client.admit('active','original_call')
        self.assertFalse(child.stop(timeout=.05));self.assertFalse(child.stop())
        gate=MaintenanceGate(directory/'gate','person-a')
        self.assertEqual(gate.status()['unknown'],2)
        self.assertEqual(gate.status()['phase'],'draining');gate.close()

    def test_invalid_configuration_does_not_spawn(self):
        with patch('maintenance_supervisor.subprocess.Popen') as spawn:
            for kwargs in ({'download':True},{'archive':True},{'cloud':'true'},{'startup_timeout':0}):
                with self.assertRaises(MaintenanceError):MaintenanceChild('person-a',65532,65532,**kwargs)
            with self.assertRaises(MaintenanceError):MaintenanceChild('person-a',True,65532)
            spawn.assert_not_called()

    def test_acknowledged_drain_retains_owner_and_finish_ipc_until_final_stop(self):
        for account in ('person-a','person-b'):
            for active in (False,True):
                directory=self.root/(account+str(active));initialize(directory,account,component_roles())
                gate=MaintenanceGate(directory/'gate',account)
                gate.release_after_review('initial_setup','a'*64);gate.close()
                with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
                    child=MaintenanceChild(account,65532,65532)
                client=load_participants(directory/'legacy',account,('original',))['original']
                if active:client.admit('before_drain','original_call')
                child.request_drain();child.request_drain()
                with self.assertRaises(MaintenanceError):client.admit('after_drain','original_call')
                if active:client.finish('before_drain',unknown=False)
                time.sleep(.15);child.check()
                with self.assertRaises(MaintenanceError):MaintenanceGate(directory/'gate',account)
                self.assertTrue((directory/'legacy'/'controller.sock').exists())
                child.confirm_workers_stopped()
                self.assertTrue(child.stop());self.assertTrue(child.process.stdout.closed)
                gate=MaintenanceGate(directory/'gate',account)
                self.assertEqual(gate.status()['phase'],'held');self.assertEqual(gate.status()['unknown'],0)
                gate.close()

    def test_missing_wrong_drain_ack_fails_without_implicit_restart(self):
        for handler in ('pass',"print('unexpected',flush=True)"):
            fixture=("import sys,time\nprint('maintenance_controller_ready',flush=True)\n"
                "assert sys.stdin.readline()=='drain\\n'\n"+handler+"\ntime.sleep(10)")
            with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(self.root,fixture)) as spawn:
                child=MaintenanceChild('person-a',65532,65532)
                with self.assertRaises(MaintenanceError):child.request_drain(timeout=.1)
                self.assertFalse(child._drain_confirmed);self.assertEqual(spawn.call_count,1)
                child.stop(timeout=.2)

    def test_invalid_stop_timeout_preserves_control_pipe_and_process(self):
        directory=self.root/'deadline';initialize(directory,'person-a',component_roles())
        with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
            child=MaintenanceChild('person-a',65532,65532)
        with self.assertRaises(MaintenanceError):child.stop(timeout=-1)
        self.assertFalse(child.process.stdout.closed);child.check()
        child.request_drain();child.confirm_workers_stopped();self.assertTrue(child.stop())

    def test_stop_without_worker_confirmation_retains_durable_runtime_uncertainty(self):
        for account in ('person-a','person-b'):
            directory=self.root/account;initialize(directory,account,component_roles())
            with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
                child=MaintenanceChild(account,65532,65532)
            with self.assertRaises(MaintenanceError):child.confirm_workers_stopped()
            child.request_drain()
            self.assertFalse(child.stop(timeout=5));self.assertEqual(child.process.returncode,1)
            gate=MaintenanceGate(directory/'gate',account)
            try:
                self.assertEqual(gate.status()['unknown'],1)
                item=gate.unknown_work()['items'][0]
                self.assertEqual(item['kind'],'supervisor');self.assertTrue(item['work_id'].startswith('runtime_'))
                with self.assertRaises(MaintenanceError):gate.begin_supervision('next_runtime')
                with self.assertRaises(MaintenanceError):gate.hold(gate.status()['maintenance_id'])
            finally:gate.close()

    def test_worker_completion_ack_must_match_and_never_implies_release(self):
        for acknowledgement in ('pass',"print('unexpected',flush=True)"):
            fixture=("import signal,time,sys\n"
                "signal.signal(signal.SIGTERM,lambda *a:sys.exit(0))\n"
                "print('maintenance_controller_ready',flush=True)\n"
                "assert sys.stdin.readline()=='drain\\n'\n"
                "print('maintenance_admission_closed',flush=True)\n"
                "assert sys.stdin.readline()=='workers_stopped\\n'\n"
                +acknowledgement+"\ntime.sleep(10)")
            with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(self.root,fixture)):
                child=MaintenanceChild('person-a',65532,65532)
            child.request_drain()
            with self.assertRaises(MaintenanceError):child.confirm_workers_stopped(timeout=.1)
            self.assertFalse(child._workers_confirmed)
            self.assertTrue(child.stop())

    def test_actual_standby_retains_controller_until_explicit_final_cleanup(self):
        from managed_runtime import enter_managed_standby,finish_managed_children
        from unittest.mock import Mock
        for account in ('person-a','person-b'):
            directory=self.root/account;initialize(directory,account,component_roles())
            with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
                child=MaintenanceChild(account,65532,65532)
            with self.assertRaises(MaintenanceError):child.hold_stopped_runtime()
            backend=self.spawn([sys.executable,'-c',
                "import signal,time;signal.signal(signal.SIGTERM,lambda *_:exit(0));print('ready',flush=True);time.sleep(60)"],stdout=subprocess.PIPE)
            self.processes.append(backend);self.addCleanup(backend.stdout.close)
            import select
            self.assertTrue(select.select([backend.stdout],[],[],5)[0]);self.assertEqual(backend.stdout.readline(),b'ready\n')
            observer=Mock();owner=Mock()
            enter_managed_standby(child,None,None,backend,observation=observer)
            self.assertEqual(backend.returncode,0);child.check();self.assertTrue(child._held_confirmed)
            observer.close.assert_not_called();owner.close.assert_not_called()
            client=load_participants(directory/'legacy',account,('original',))['original']
            with self.assertRaises(MaintenanceError):client.admit('held','original_call')
            enter_managed_standby(child,None,None,backend,observation=observer)
            finish_managed_children(child,None,None,backend,owner,observation=observer)
            observer.close.assert_called_once();owner.close.assert_called_once()

    def test_unsolicited_signals_cannot_confirm_runtime_completion(self):
        for account in ('person-a','person-b','gateway'):
            directory=self.root/account
            initialize(directory,account,component_roles(gateway=account=='gateway'))
            with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
                child=MaintenanceChild(account,65532,65532,gateway=account=='gateway')
            child.process.send_signal(signal.SIGUSR1)
            child.process.send_signal(signal.SIGUSR2)
            time.sleep(.15);child.check()
            self.assertFalse(child.stop())
            gate=MaintenanceGate(directory/'gate',account)
            try:self.assertEqual(gate.status()['unknown'],1)
            finally:gate.close()

    def test_closed_or_malformed_control_retains_unconfirmed_runtime(self):
        for index,command in enumerate((None,b'workers_stopped\n',b'hold\n',b'bad\n',b'x'*33,
                                        b'drain\nworkers_stopped\n')):
            directory=self.root/str(index)
            initialize(directory,'person-a',component_roles())
            with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
                child=MaintenanceChild('person-a',65532,65532)
            # Fresh held state alone must not authorize a completion command.
            if command is not None:
                child.process.stdin.write(command);child.process.stdin.flush()
            else:child.process.stdin.close()
            child.process.wait(timeout=5)
            self.assertFalse(child.stop())
            gate=MaintenanceGate(directory/'gate','person-a')
            try:self.assertEqual(gate.status()['unknown'],1)
            finally:gate.close()


if __name__=='__main__':unittest.main()
