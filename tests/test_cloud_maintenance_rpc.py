import http.client
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import time
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_maintenance_gate import MaintenanceGate,MaintenanceError
from cloud_maintenance_rpc import MaintenanceSocket,ParticipantRPC


class MaintenanceRPCTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.path=self.root/'ipc.sock'
        self.gate=MaintenanceGate(self.root/'gate','person-a',initialize=True)
        self.addCleanup(self.gate.close)
        self.gate.release_after_review('initial_setup','a'*64)
        self.config={'original':{'token':'o'*32,'kinds':['original_call']},'worker':{'token':'w'*32,'kinds':['provider','upload']}}
        self.listener=MaintenanceSocket(self.path,self.gate,self.config);self.listener.start();self.addCleanup(self.listener.close)

    def call(self,value,token='o'*32,path='/participant',raw=None,declared_length=None):
        conn=http.client.HTTPConnection('localhost',timeout=3)
        sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);sock.settimeout(3);sock.connect(str(self.path));conn.sock=sock
        try:
            body=raw if raw is not None else json.dumps(value).encode()
            headers={'Content-Type':'application/json','Authorization':'Bearer '+token}
            if declared_length is not None:
                # Verify rejection before uploading an oversized body. Sending
                # it races the server's intentional early connection close.
                headers['Content-Length']=str(declared_length);body=None
            conn.request('POST',path,body,headers)
            response=conn.getresponse();return response.status,json.loads(response.read())
        finally:conn.close()

    def test_real_socket_admission_and_closed_gate(self):
        self.assertEqual(os.stat(self.path).st_mode&0o777,0o600)
        self.assertEqual(self.call({'operation':'admit','work_id':'one','kind':'original_call'}),(200,{'result':{'admitted':True}}))
        self.gate.drain('maintenance')
        self.assertEqual(self.call({'operation':'admit','work_id':'two','kind':'original_call'})[0],400)
        self.assertEqual(self.call({'operation':'finish','work_id':'one','outcome':'known'})[0],200)
        self.assertEqual(self.gate.hold('maintenance')['phase'],'held')

    def test_same_local_id_is_namespaced_and_cannot_finish_foreign_work(self):
        self.call({'operation':'admit','work_id':'same','kind':'original_call'})
        self.assertEqual(self.call({'operation':'finish','work_id':'same','outcome':'known'},token='w'*32)[0],400)
        self.assertEqual(self.gate.status()['active'],1)
        self.assertEqual(self.call({'operation':'admit','work_id':'same','kind':'provider'},token='w'*32)[0],200)
        self.call({'operation':'finish','work_id':'same','outcome':'known'},token='w'*32)
        self.assertEqual(self.gate.status()['active'],1)

    def test_bad_auth_kind_account_and_admin_methods_do_not_change_gate(self):
        requests=[({'operation':'admit','work_id':'x','kind':'provider'},'o'*32),
                  ({'operation':'admit','work_id':'x','kind':'original_call'},'x'*32),
                  ({'operation':'admit','work_id':'x','kind':'original_call','account':'person-b'},'o'*32)]
        for op in ('drain','hold','release_after_review','reconcile','status'):
            requests.append(({'operation':op,'work_id':'x'},'o'*32))
        for value,token in requests:
            status,body=self.call(value,token)
            self.assertEqual(status,400);self.assertNotIn(token,json.dumps(body))
        self.assertEqual(self.gate.status()['active'],0)
        self.assertEqual(self.gate.status()['phase'],'open')

    def test_duplicate_or_uncertain_work_is_not_authorized_for_redispatch(self):
        args={'operation':'admit','work_id':'lost','kind':'provider'}
        self.assertEqual(self.call(args,token='w'*32)[0],200)
        self.assertEqual(self.call(args,token='w'*32)[0],400)
        self.assertEqual(self.call({'operation':'finish','work_id':'lost','outcome':'unknown'},token='w'*32)[0],200)
        self.assertEqual(self.call({'operation':'finish','work_id':'lost','outcome':'known'},token='w'*32)[0],400)
        self.assertEqual(self.gate.status()['unknown'],1)

    def test_malformed_duplicate_oversized_and_foreign_paths_denied(self):
        for raw in (b'{"operation":"admit","operation":"finish"}',b'[]',b'\xff'):
            self.assertEqual(self.call(None,raw=raw)[0],400)
        self.assertEqual(self.call(None,declared_length=4097)[0],413)
        self.assertEqual(self.call({'operation':'admit','work_id':'x','kind':'original_call'},path='/participant?x=1')[0],400)
        self.assertEqual(self.gate.status()['active'],0)

    def test_configuration_and_existing_socket_are_not_replaced(self):
        for config in ({}, {'bad':{'token':'short','kinds':['provider']}},
                       {'a':{'token':'x'*32,'kinds':['provider']},'b':{'token':'x'*32,'kinds':['upload']}}):
            with self.assertRaises(MaintenanceError):ParticipantRPC(self.gate,config)
        with self.assertRaises(MaintenanceError):MaintenanceSocket(self.path,self.gate,self.config)
        self.assertTrue(self.path.exists())
        self.assertEqual(self.call({'operation':'admit','work_id':'still_works','kind':'original_call'})[0],200)


    def test_slow_headers_have_whole_connection_deadline(self):
        sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);sock.settimeout(4)
        try:
            sock.connect(str(self.path));started=time.monotonic()
            sock.sendall(b'POST /participant HTTP/1.0\r\n')
            self.assertEqual(sock.recv(1),b'')
            self.assertLess(time.monotonic()-started,3.5)
        finally:sock.close()
        self.assertEqual(self.gate.status()['active'],0)

    def test_two_account_sockets_reject_foreign_credentials(self):
        other_gate=MaintenanceGate(self.root/'other-gate','person-b',initialize=True)
        self.addCleanup(other_gate.close)
        other_gate.release_after_review('initial_setup','b'*64)
        other_path=self.root/'b.sock'
        other=MaintenanceSocket(other_path,other_gate,{'original':{'token':'b'*32,'kinds':['original_call']}})
        other.start();self.addCleanup(other.close)
        args={'operation':'admit','work_id':'same','kind':'original_call'}
        self.assertEqual(self.call(args,token='b'*32)[0],400)
        self.assertEqual(self.call(args)[0],200)
        original_path=self.path;self.path=other_path
        try:
            self.assertEqual(self.call(args)[0],400)
            self.assertEqual(self.call(args,token='b'*32)[0],200)
            self.call({'operation':'finish','work_id':'same','outcome':'known'},token='b'*32)
        finally:self.path=original_path
        self.assertEqual(self.gate.status()['active'],1)
        self.assertEqual(other_gate.status()['active'],0)

    def test_rpc_origin_comes_from_authenticated_actor_not_client_fields(self):
        for token,kind in (('o'*32,'original_call'),('w'*32,'provider')):
            self.assertEqual(self.call({'operation':'admit','work_id':'same','kind':kind},token=token)[0],200)
            self.assertEqual(self.call({'operation':'finish','work_id':'same','outcome':'unknown'},token=token)[0],200)
        result=self.gate.unknown_work()
        self.assertEqual({item['participant'] for item in result['items']},{'original','worker'})
        self.assertEqual({item['local_work_id'] for item in result['items']},{'same'})
        self.assertEqual(len({item['work_id'] for item in result['items']}),2)
        self.assertNotIn('o'*32,json.dumps(result));self.assertNotIn('w'*32,json.dumps(result))
        self.assertEqual(self.call({'operation':'admit','work_id':'spoof','kind':'original_call','participant':'worker'})[0],400)
        self.assertEqual(self.gate.status()['unknown'],2)
