import sys
from pathlib import Path
import unittest
import threading
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'));sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
from managed_runtime import finish_managed_children,wait_managed_backend,enter_managed_standby
from cloud_maintenance_gate import MaintenanceError


class ManagedRuntimeTests(unittest.TestCase):
    def fixture(self):
        order=[]
        controller,publisher,media,backend,owner=[Mock() for _ in range(5)]
        controller.request_drain.side_effect=lambda:order.append('drain')
        controller.confirm_workers_stopped.side_effect=lambda:order.append('confirmed')
        controller.stop.side_effect=lambda:order.append('controller') or True
        publisher.stop.side_effect=lambda:order.append('publisher') or True
        media.stop.side_effect=lambda:order.append('media') or True
        backend.returncode=0
        backend.poll.return_value=None
        backend.terminate.side_effect=lambda:order.append('backend')
        backend.wait.side_effect=lambda **kw:order.append('backend-exited')
        owner.close.side_effect=lambda:order.append('owner')
        return order,controller,publisher,media,backend,owner

    def test_resume_listener_closes_before_drain_and_failure_retains_ownership(self):
        for failed in (False,True):
            order,c,p,m,b,o=self.fixture();resume=Mock()
            def close():
                order.append('resume')
                if failed:raise RuntimeError('resume close not confirmed')
            resume.close.side_effect=close
            if failed:
                with self.assertRaises(MaintenanceError):
                    finish_managed_children(c,p,m,b,o,resume_service=resume)
                c.confirm_workers_stopped.assert_not_called();o.close.assert_not_called()
            else:
                finish_managed_children(c,p,m,b,o,resume_service=resume)
                c.confirm_workers_stopped.assert_called_once();o.close.assert_called_once()
            self.assertLess(order.index('resume'),order.index('drain'))
            p.stop.assert_called_once();m.stop.assert_called_once();c.stop.assert_called_once()

    def test_resume_listener_loss_exits_running_and_held_parent(self):
        for held in (False,True):
            _,c,p,m,b,_=self.fixture();stop=threading.Event();observation=Mock();resume=Mock()
            requested=threading.Event()
            if held:
                requested.set()
                resume.check.side_effect=[None,RuntimeError('resume listener lost')]
            else:resume.check.side_effect=RuntimeError('resume listener lost')
            with self.assertRaisesRegex(RuntimeError,'resume listener lost'):
                wait_managed_backend(b,c,p,stop,m,observation=observation,
                    standby_requested=requested,resume_service=resume)
            self.assertEqual(resume.check.call_count,2 if held else 1)
            if held:c.hold_stopped_runtime.assert_called_once()
            else:c.hold_stopped_runtime.assert_not_called()

    def test_recovery_stops_before_status_owner_and_failure_blocks_release(self):
        for failed in (False,True):
            order,c,p,m,b,o=self.fixture();recovery=Mock()
            def close():
                order.append('recovery')
                if failed:raise RuntimeError('worker still alive')
            recovery.close.side_effect=close
            if failed:
                with self.assertRaises(MaintenanceError):
                    finish_managed_children(c,p,m,b,o,recovery_service=recovery)
                c.confirm_workers_stopped.assert_not_called();o.close.assert_not_called()
            else:
                finish_managed_children(c,p,m,b,o,recovery_service=recovery)
                o.close.assert_called_once()
            self.assertLess(order.index('recovery'),order.index('controller'))

    def test_recovery_listener_failure_stops_active_parent_polling(self):
        order,c,p,m,b,o=self.fixture();recovery=Mock()
        recovery.check.side_effect=RuntimeError('listener lost')
        with self.assertRaises(RuntimeError):
            wait_managed_backend(b,c,p,threading.Event(),m,recovery_service=recovery)
        recovery.check.assert_called_once()

    def test_drain_first_controller_wait_and_owner_release_last(self):
        order,c,p,m,b,o=self.fixture();finish_managed_children(c,p,m,b,o)
        self.assertEqual(order,['drain','publisher','media','backend','backend-exited','confirmed','controller','owner'])

    def test_failed_worker_cleanup_does_not_skip_other_workers_or_release_owner(self):
        for failure in ('publisher','media','controller'):
            order,c,p,m,b,o=self.fixture()
            if failure=='publisher':p.stop.side_effect=lambda:False
            elif failure=='media':m.stop.side_effect=OSError('synthetic worker failure')
            else:c.stop.side_effect=lambda:False
            with self.assertRaises(MaintenanceError):finish_managed_children(c,p,m,b,o)
            b.terminate.assert_called_once();c.stop.assert_called_once();o.close.assert_not_called()
            if failure!='controller':c.confirm_workers_stopped.assert_not_called()

    def test_failed_drain_request_still_stops_dependents_without_releasing_owner(self):
        order,c,p,m,b,o=self.fixture();c.request_drain.side_effect=OSError('synthetic controller loss')
        with self.assertRaises(MaintenanceError):finish_managed_children(c,p,m,b,o)
        p.stop.assert_called_once();m.stop.assert_called_once();c.stop.assert_called_once();o.close.assert_not_called()

    def test_unclean_media_or_backend_never_releases_owner_and_stops_controller(self):
        for failure in ('media','backend'):
            order,c,p,m,b,o=self.fixture()
            if failure=='media':m.stop.side_effect=lambda:False
            else:b.returncode=1
            with self.assertRaises(MaintenanceError):finish_managed_children(c,p,m,b,o)
            b.terminate.assert_called_once();c.stop.assert_called_once();o.close.assert_not_called()
            c.confirm_workers_stopped.assert_not_called()

    def test_parent_failure_and_lost_worker_ack_preserve_uncertain_shutdown(self):
        for failure in ('parent','confirmation'):
            order,c,p,m,b,o=self.fixture()
            if failure=='confirmation':c.confirm_workers_stopped.side_effect=RuntimeError('fixture acknowledgement loss')
            with self.assertRaises(MaintenanceError):
                finish_managed_children(c,p,m,b,o,failure_pending=failure=='parent')
            c.stop.assert_called_once();o.close.assert_not_called()
            if failure=='parent':c.confirm_workers_stopped.assert_not_called()

    def test_observation_stops_before_status_owner_and_retains_failed_cleanup(self):
        for failed in (False,True):
            order,c,p,m,b,o=self.fixture();observation=Mock()
            def close():
                order.append('observation')
                if failed:raise RuntimeError('reader still running')
            observation.close.side_effect=close
            if failed:
                with self.assertRaises(MaintenanceError):
                    finish_managed_children(c,p,m,b,o,observation=observation)
                c.confirm_workers_stopped.assert_not_called();o.close.assert_not_called()
            else:
                finish_managed_children(c,p,m,b,o,observation=observation)
                self.assertLess(order.index('observation'),order.index('confirmed'))
            self.assertLess(order.index('observation'),order.index('controller'))
            c.stop.assert_called_once();m.stop.assert_called_once()

    def test_observation_loss_ends_wait_without_restart(self):
        backend,controller,publisher,stop,observation=[Mock() for _ in range(5)]
        backend.poll.return_value=None;stop.is_set.return_value=False
        observation.check.side_effect=RuntimeError('listener stopped')
        with self.assertRaisesRegex(RuntimeError,'listener stopped'):
            wait_managed_backend(backend,controller,publisher,stop,observation=observation)
        stop.wait.assert_not_called();backend.terminate.assert_not_called()

    def test_standby_listener_close_failure_still_stops_all_workers_and_retains_owner(self):
        order,c,p,m,b,o=self.fixture();observation=Mock();service=Mock()
        service.close.side_effect=RuntimeError('fixture listener still running')
        with self.assertRaises(MaintenanceError):
            finish_managed_children(c,p,m,b,o,observation=observation,standby_service=service)
        service.close.assert_called_once();observation.close.assert_called_once();c.stop.assert_called_once()
        p.stop.assert_called_once();m.stop.assert_called_once();b.terminate.assert_called_once()
        c.confirm_workers_stopped.assert_not_called();o.close.assert_not_called()

    def test_standby_retains_observation_controller_and_owner_until_final_close(self):
        order,c,p,m,b,o=self.fixture();observation=Mock()
        c.hold_stopped_runtime.side_effect=lambda:order.append('held')
        enter_managed_standby(c,p,m,b,observation=observation)
        self.assertEqual(order,['drain','publisher','media','backend','backend-exited','confirmed','held'])
        observation.close.assert_not_called();c.stop.assert_not_called();o.close.assert_not_called()
        finish_managed_children(c,p,m,b,o,observation=observation)
        observation.close.assert_called_once();c.stop.assert_called_once();o.close.assert_called_once()

    def test_standby_failure_never_confirms_or_releases(self):
        for failure in ('drain','publisher','media','backend'):
            order,c,p,m,b,o=self.fixture();observation=Mock()
            if failure=='drain':c.request_drain.side_effect=RuntimeError('fixture')
            if failure=='publisher':p.stop.side_effect=lambda:False
            if failure=='media':m.stop.side_effect=lambda:False
            if failure=='backend':b.returncode=1
            with self.assertRaises(MaintenanceError):enter_managed_standby(c,p,m,b,observation=observation)
            c.confirm_workers_stopped.assert_not_called();c.hold_stopped_runtime.assert_not_called()
            observation.close.assert_not_called();c.stop.assert_not_called();o.close.assert_not_called()
            b.terminate.assert_called_once()

    def test_standby_unknown_hold_or_observer_loss_is_not_success(self):
        for failure in ('hold','observer'):
            order,c,p,m,b,o=self.fixture();observation=Mock()
            if failure=='hold':c.hold_stopped_runtime.side_effect=RuntimeError('unknown job')
            else:observation.check.side_effect=[None,RuntimeError('lost')]
            with self.assertRaises(MaintenanceError):enter_managed_standby(c,p,m,b,observation=observation)
            c.stop.assert_not_called();observation.close.assert_not_called();o.close.assert_not_called()

    def test_wait_standby_stays_held_until_stop_even_if_request_is_cleared(self):
        order,c,p,m,b,o=self.fixture();observation=Mock();stop=threading.Event();request=threading.Event();request.set()
        waits=[0]
        def wait(_):
            request.clear();waits[0]+=1
            if waits[0]==2:stop.set()
        stop.wait=Mock(side_effect=wait)
        self.assertEqual(wait_managed_backend(b,c,p,stop,m,observation=observation,standby_requested=request),0)
        c.hold_stopped_runtime.assert_called_once();c.stop.assert_not_called();observation.close.assert_not_called()
        self.assertEqual(b.poll.call_count,2);self.assertEqual(stop.wait.call_count,2)
        b.terminate.assert_called_once();p.stop.assert_called_once();m.stop.assert_called_once()

    def test_wait_rejects_unbound_requests_without_stopping_workers(self):
        order,c,p,m,b,o=self.fixture()
        for kwargs in ({'standby_requested':True,'observation':Mock()}, {'standby_requested':threading.Event()}):
            with self.assertRaises(MaintenanceError):wait_managed_backend(b,c,p,Mock(),m,**kwargs)
        b.poll.assert_not_called();c.request_drain.assert_not_called()

    def test_disabled_path_keeps_existing_media_backend_ownership_order(self):
        order,c,p,m,b,o=self.fixture();finish_managed_children(None,None,m,b,o)
        self.assertEqual(order,['media','backend','backend-exited','owner'])

    def test_wait_checks_dependencies_and_propagates_failure(self):
        backend,controller,publisher,stop=[Mock() for _ in range(4)]
        backend.poll.side_effect=[None,None,0];backend.returncode=0;stop.is_set.return_value=False
        self.assertEqual(wait_managed_backend(backend,controller,publisher,stop),0)
        self.assertEqual(controller.check.call_count,2);self.assertEqual(publisher.check.call_count,2)
        backend.poll.side_effect=None;backend.poll.return_value=None
        controller.check.side_effect=MaintenanceError('fixture loss')
        with self.assertRaises(MaintenanceError):wait_managed_backend(backend,controller,publisher,stop)
        stop.is_set.return_value=True
        self.assertEqual(wait_managed_backend(backend,controller,publisher,stop),0)

    def test_media_loss_ends_wait_without_restarting_or_releasing(self):
        backend,controller,publisher,stop,media=[Mock() for _ in range(5)]
        backend.poll.return_value=None;stop.is_set.return_value=False
        media.check.side_effect=RuntimeError('fixture media exit')
        with self.assertRaisesRegex(RuntimeError,'fixture media exit'):
            wait_managed_backend(backend,controller,publisher,stop,media)
        controller.check.assert_called_once();publisher.check.assert_called_once()
        stop.wait.assert_not_called();backend.terminate.assert_not_called()


if __name__=='__main__':unittest.main()
