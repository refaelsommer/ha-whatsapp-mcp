from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock,patch
ROOT=Path(__file__).parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'candidates')]
from gateway_observation import GatewayObservation
from cloud_maintenance_gate import MaintenanceError


class GatewayObservationTests(unittest.TestCase):
    def fixture(self):
        controller,observer,certificates=Mock(),Mock(),Mock()
        controller.stop.return_value=True
        with patch('gateway_observation.MaintenanceChild',return_value=controller) as factory,patch('gateway_observation.open_observation',return_value=observer):
            owner=GatewayObservation('/data','a'*64)
        self.assertTrue(factory.call_args.kwargs['direct_identity'])
        self.assertTrue(factory.call_args.kwargs['gateway'])
        return owner,controller,observer,certificates

    def test_success_stops_observer_before_owner_and_cleans_once(self):
        owner,c,o,cert=self.fixture();order=[]
        c.request_drain.side_effect=lambda:order.append('drain')
        o.close.side_effect=lambda:order.append('observer')
        c.confirm_workers_stopped.side_effect=lambda:order.append('confirmed')
        c.stop.side_effect=lambda:order.append('controller') or True
        child=Mock();child.poll.return_value=None;child.wait.return_value=0
        owner.close([child],None,cert);owner.close([child],None,cert)
        self.assertEqual(order,['drain','observer','confirmed','controller'])
        child.terminate.assert_called_once();cert.cleanup.assert_called_once()
        with self.assertRaises(MaintenanceError):owner.check()

    def test_failed_exit_cleanup_or_parent_never_acknowledges(self):
        for failure in ('timeout','exit','observer','drain','parent','panel'):
            owner,c,o,cert=self.fixture();children=[Mock(),Mock()];panel=Mock();panel.stop.return_value=True
            for child in children:child.poll.return_value=None;child.wait.return_value=0
            if failure=='timeout':children[0].wait.side_effect=[subprocess.TimeoutExpired('fixture',1),0]
            if failure=='exit':children[0].wait.return_value=1
            if failure=='observer':o.close.side_effect=RuntimeError('private')
            if failure=='drain':c.request_drain.side_effect=RuntimeError('private')
            if failure=='panel':panel.stop.return_value=False
            with self.assertRaisesRegex(MaintenanceError,'^Gateway shutdown requires review$'):
                owner.close(children,panel,cert,failure_pending=failure=='parent')
            children[1].wait.assert_called_once();o.close.assert_called_once();c.stop.assert_called_once()
            c.confirm_workers_stopped.assert_not_called();cert.cleanup.assert_not_called()

    def test_standby_listener_close_failure_retains_resources_but_stops_other_owners(self):
        owner,c,o,cert=self.fixture();child=Mock();child.poll.return_value=None;child.wait.return_value=0
        service=Mock();service.close.side_effect=RuntimeError('fixture listener still running')
        with self.assertRaises(MaintenanceError):owner.close([child],None,cert,standby_service=service)
        service.close.assert_called_once();o.close.assert_called_once();c.stop.assert_called_once()
        child.terminate.assert_called_once();c.confirm_workers_stopped.assert_not_called();cert.cleanup.assert_not_called()

    def test_recovery_cleanup_order_and_failure_retains_resources(self):
        for failed in (False,True):
            owner,c,o,cert=self.fixture();order=[];service=Mock()
            def close():
                order.append('recovery')
                if failed:raise RuntimeError('worker retained')
            service.close.side_effect=close
            o.close.side_effect=lambda:order.append('observer')
            c.stop.side_effect=lambda:order.append('controller') or True
            if failed:
                with self.assertRaises(MaintenanceError):owner.close([],None,cert,recovery_service=service)
                c.confirm_workers_stopped.assert_not_called();cert.cleanup.assert_not_called()
            else:owner.close([],None,cert,recovery_service=service)
            self.assertEqual(order,['recovery','observer','controller'])

    def test_standby_checks_clean_routes_and_retains_observer_until_final_close(self):
        owner,c,o,cert=self.fixture();child=Mock();child.poll.return_value=None;child.wait.return_value=0
        owner.standby([child],None)
        c.confirm_workers_stopped.assert_called_once();c.hold_stopped_runtime.assert_called_once()
        c.stop.assert_not_called();o.close.assert_not_called();cert.cleanup.assert_not_called()
        self.assertFalse(owner._closed)
        owner.close([child],None,cert)
        c.stop.assert_called_once();o.close.assert_called_once();cert.cleanup.assert_called_once()

    def test_standby_failure_retains_owner_without_confirming_workers(self):
        for failure in ('timeout','exit','drain','panel'):
            owner,c,o,cert=self.fixture();children=[Mock(),Mock()];panel=Mock();panel.stop.return_value=True
            for child in children:child.poll.return_value=None;child.wait.return_value=0
            if failure=='timeout':children[0].wait.side_effect=[subprocess.TimeoutExpired('fixture',1),0]
            if failure=='exit':children[0].wait.return_value=1
            if failure=='drain':c.request_drain.side_effect=RuntimeError('fixture')
            if failure=='panel':panel.stop.return_value=False
            with self.assertRaises(MaintenanceError):owner.standby(children,panel)
            children[1].wait.assert_called_once();c.confirm_workers_stopped.assert_not_called()
            c.hold_stopped_runtime.assert_not_called();c.stop.assert_not_called();o.close.assert_not_called()

    def test_partial_startup_stops_owner_without_finishing_ticket(self):
        controller=Mock()
        with patch('gateway_observation.MaintenanceChild',return_value=controller),patch('gateway_observation.open_observation',side_effect=RuntimeError('private')):
            with self.assertRaisesRegex(MaintenanceError,'^Gateway observation startup failed$'):GatewayObservation('/data','a'*64)
        controller.stop.assert_called_once();controller.confirm_workers_stopped.assert_not_called()


if __name__=='__main__':unittest.main()
