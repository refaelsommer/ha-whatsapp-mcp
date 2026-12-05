import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).parents[1]/'whatsapp_mcp_gateway'))
from file_send import FileService, load_files


class FileSendTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.release=threading.Event()
        self.entered=threading.Event()
        def send(payload):
            self.entered.set()
            if not self.release.wait(3):raise TimeoutError()
            return 'TEST_RECEIPT'
        self.backend=Mock()
        self.backend.send.side_effect=send
        self.service=FileService({a:(frozenset({'100@s.whatsapp.net'}),self.backend)
            for a in ('person-a','person-b')},self.temp.name)
        self.args=dict(request_key='test1',recipient='100@s.whatsapp.net',
            source_url='https://example.invalid/file?private=signed',file_name='fixture.bin')
        def cleanup():
            self.release.set()
            for thread in list(self.service._active.values()):thread.join(4)
            self.service.close()
        self.addCleanup(cleanup)

    def terminal(self,account,job):
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            value=self.service.call(account,'file_send_status',{'job_id':job})
            if value['state']!='dispatching':return value
            time.sleep(.01)
        self.fail('Worker did not finish')

    def test_immediate_job_retry_receipt_and_no_url_persistence(self):
        start=time.monotonic()
        job=self.service.call('person-a','send_file',self.args)
        self.assertLess(time.monotonic()-start,1)
        self.assertTrue(self.entered.wait(1))
        self.assertEqual(self.service.call('person-a','send_file',self.args),job)
        self.assertEqual(self.backend.send.call_count,1)
        with self.assertRaises(ValueError):
            self.service.call('person-b','file_send_status',{'job_id':job['job_id']})
        self.release.set()
        result=self.terminal('person-a',job['job_id'])
        self.assertEqual(result['state'],'succeeded')
        self.assertEqual(result['message_id'],'TEST_RECEIPT')
        self.assertEqual(self.service.call('person-a','send_file',self.args),result)
        self.assertNotIn(b'private=signed',(Path(self.temp.name)/'send.sqlite3').read_bytes())

    def test_denied_recipient_and_changed_retry_do_not_send(self):
        with self.assertRaises(ValueError):
            self.service.call('person-a','send_file',dict(self.args,recipient='999@s.whatsapp.net'))
        self.backend.send.assert_not_called()
        self.service.call('person-a','send_file',self.args)
        with self.assertRaises(ValueError):
            self.service.call('person-a','send_file',dict(self.args,file_name='changed.bin'))
        self.assertTrue(self.entered.wait(1))
        self.assertEqual(self.backend.send.call_count,1)

    def test_lost_receipt_is_not_retried(self):
        self.backend.send.side_effect=TimeoutError('private provider details')
        job=self.service.call('person-b','send_file',self.args)
        result=self.terminal('person-b',job['job_id'])
        self.assertEqual(result['state'],'unknown_outcome')
        self.assertEqual(self.service.call('person-b','send_file',self.args),result)
        self.backend.send.assert_called_once()

    def test_disabled_configuration_creates_no_storage(self):
        root=Path(self.temp.name)/'disabled'
        service=load_files({},root)
        self.assertEqual(service.catalog('person-a'),[])
        self.assertFalse(root.exists())
        service.close()


    def test_restart_retains_uncertain_intent_without_send(self):
        key='orphan'
        job=self.service.ledger.reserve('person-a','approval',key,'a'*64)
        self.service.ledger.claim('person-a',job['job_id'],'a'*64)
        bindings=self.service.bindings
        self.service.close()
        self.service=FileService(bindings,self.temp.name)
        result=self.service.call('person-a','file_send_status',{'job_id':job['job_id']})
        self.assertEqual(result['state'],'unknown_outcome')
        self.backend.send.assert_not_called()

    def test_real_http_returns_jobs_for_both_accounts_without_waiting_for_send(self):
        import pilot
        from urllib.request import Request,urlopen
        with patch.object(pilot,'files',self.service):
            server=pilot.make_server(0)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                def rpc(account,method,params):
                    body=json.dumps(dict(jsonrpc='2.0',id=1,method=method,params=params)).encode()
                    with urlopen(Request(f'http://127.0.0.1:{server.server_port}/{account}/mcp',
                        data=body,headers={'Content-Type':'application/json'}),timeout=2) as r:
                        return json.load(r)['result']
                for account in ('person-a','person-b'):
                    tools=rpc(account,'tools/list',{})['tools']
                    self.assertIn('send_file',[t['name'] for t in tools])
                    result=rpc(account,'tools/call',dict(name='send_file',arguments=self.args))
                    self.assertFalse(result['isError'])
                    self.assertEqual(result['structuredContent']['state'],'dispatching')
                    self.assertFalse(self.release.is_set())
                    other='person-b' if account=='person-a' else 'person-a'
                    denied=rpc(other,'tools/call',dict(name='file_send_status',
                        arguments={'job_id':result['structuredContent']['job_id']}))
                    self.assertTrue(denied['isError'])
                self.release.set()
            finally:server.shutdown();server.server_close();thread.join(2)


if __name__=='__main__':unittest.main()
