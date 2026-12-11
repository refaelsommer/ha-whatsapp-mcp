import json
from pathlib import Path
import socket
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_maintenance_gate import MaintenanceGate,MaintenanceError
from cloud_maintenance_rpc import MaintenanceSocket,_Handler
from cloud_maintenance_client import MaintenanceClient


class MaintenanceClientTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.path=self.root/'ipc.sock'
        self.gate=MaintenanceGate(self.root/'gate','person-a',initialize=True);self.addCleanup(self.gate.close)
        self.gate.release_after_review('initial_setup','a'*64)
        self.server=MaintenanceSocket(self.path,self.gate,{'worker':{'token':'w'*32,'kinds':['provider']}})
        self.server.start();self.addCleanup(self.server.close)
        self.client=MaintenanceClient(self.path,'w'*32,timeout=.15)

    def test_admission_and_explicit_outcomes_use_real_socket(self):
        self.client.admit('job','provider');self.assertEqual(self.gate.status()['active'],1)
        self.client.finish('job',unknown=True);self.assertEqual(self.gate.status()['unknown'],1)
        with self.assertRaises(MaintenanceError):self.client.finish('job')
        self.assertNotIn('w'*32,repr(self.client))

    def test_closed_wrong_credentials_and_wrong_kind_never_admit(self):
        with self.assertRaises(MaintenanceError):MaintenanceClient(self.path,'x'*32).admit('wrong','provider')
        with self.assertRaises(MaintenanceError):self.client.admit('wrong_kind','original_call')
        self.gate.drain('closed')
        with self.assertRaises(MaintenanceError):self.client.admit('closed','provider')
        self.assertEqual(self.gate.status()['active'],0)

    def test_lost_admission_reply_does_not_retry_committed_ticket(self):
        calls=[];original=self.server.server.rpc.call
        def counted(*args):calls.append(args[1]['operation']);return original(*args)
        def disconnect(handler,*_):handler.connection.shutdown(socket.SHUT_RDWR)
        with patch.object(self.server.server.rpc,'call',side_effect=counted),patch.object(_Handler,'respond',disconnect):
            with self.assertRaises(MaintenanceError):self.client.admit('lost','provider')
        self.assertEqual(calls,['admit']);self.assertEqual(self.gate.status()['active'],1)
        with self.assertRaises(MaintenanceError):self.client.admit('lost','provider')
        self.assertEqual(self.gate.status()['active'],1)

    def test_lost_finish_reply_records_once_without_resending_work(self):
        self.client.admit('job','provider')
        def disconnect(handler,*_):handler.connection.shutdown(socket.SHUT_RDWR)
        with patch.object(_Handler,'respond',disconnect):
            with self.assertRaises(MaintenanceError):self.client.finish('job')
        self.assertEqual(self.gate.status()['completed'],1)
        self.assertEqual(self.gate.status()['active'],0)

    def test_malformed_response_never_confirms_admission(self):
        for index,raw in enumerate((b'{"result":{"admitted":1}}',b'{"result":{"admitted":true,"extra":true}}',
                    b'{"result":{"admitted":true,"admitted":true}}',b'{"result":{"outcome_recorded":true}}')):
            def reply(handler,*_):
                handler.send_response(200);handler.send_header('Content-Type','application/json')
                handler.send_header('Content-Length',str(len(raw)));handler.end_headers();handler.wfile.write(raw)
            with patch.object(_Handler,'respond',reply),self.assertRaises(MaintenanceError):
                self.client.admit('case_'+str(index),'provider')
        # Malformed confirmations can follow committed admissions: never infer
        # absence from client-side parsing failure.
        self.assertGreater(self.gate.status()['active'],0)

    def test_no_socket_fallback_and_private_permissions_required(self):
        with self.assertRaises(MaintenanceError):MaintenanceClient(self.root/'missing','w'*32).admit('x','provider')
        self.path.chmod(0o666)
        with self.assertRaises(MaintenanceError):self.client.admit('x','provider')
        self.path.chmod(0o600)
        alias=self.root/'alias';alias.symlink_to(self.path)
        with self.assertRaises(MaintenanceError):MaintenanceClient(alias,'w'*32).admit('x','provider')
        self.assertEqual(self.gate.status()['active'],0)

    def test_slow_confirmation_expires_without_retry(self):
        original=_Handler.respond
        def slow(handler,*args):time.sleep(.35);original(handler,*args)
        started=time.monotonic()
        with patch.object(_Handler,'respond',slow),self.assertRaises(MaintenanceError):self.client.admit('slow','provider')
        self.assertLess(time.monotonic()-started,.6)
        self.assertEqual(self.gate.status()['active'],1)

    def test_invalid_configuration_and_arguments(self):
        for path,token,timeout in [('relative','w'*32,1),(self.path,'short',1),(self.path,'w'*32,3),
                                   (self.path,'w'*32,float('nan')), (self.path,'w'*32,10**500)]:
            with self.assertRaises(MaintenanceError):MaintenanceClient(path,token,timeout)
        with self.assertRaises(MaintenanceError):self.client.admit('../x','provider')
        with self.assertRaises(MaintenanceError):self.client.finish('x',unknown=1)
        self.assertEqual(self.gate.status()['active'],0)


    def test_redirect_ambiguous_and_oversized_responses_never_confirm(self):
        for index,mode in enumerate(('redirect','duplicate_length','too_large','compressed','truncated')):
            def reply(handler,*_):
                raw=b'{"result":{"admitted":true}}'
                handler.send_response(302 if mode=='redirect' else 200)
                handler.send_header('Content-Type','application/json')
                if mode=='redirect':handler.send_header('Location','https://invalid.example/private')
                if mode=='compressed':handler.send_header('Content-Encoding','gzip')
                length=5000 if mode=='too_large' else len(raw)+10 if mode=='truncated' else len(raw)
                handler.send_header('Content-Length',str(length))
                if mode=='duplicate_length':handler.send_header('Content-Length',str(length))
                handler.end_headers();handler.wfile.write(raw)
            with patch.object(_Handler,'respond',reply),self.assertRaises(MaintenanceError):
                self.client.admit('header_'+str(index),'provider')
        self.assertEqual(self.gate.status()['active'],5)
