import json
import ssl
import unittest
from pathlib import Path
from unittest.mock import Mock

import test_cloud_resume_dispatch as fixtures
import test_cloud_standby_authorization as tls_fixture
from cloud_parent_resume import ParentResumeRequests
from cloud_resume_reader import ResumeConsentReader
from cloud_resume_dispatch import ResumeDispatch
from cloud_resume_authorization import (ResumeAuthorizationRPC,ResumeAuthorizationServer,
    ResumeAuthorizationClient,ResumeAuthorizationTransport)
from cloud_resume_transport import ParentResumeRPC,ResumeServer,ResumeClient,ResumeTransport


class ResumeTransportTests(unittest.TestCase):
    setUp=fixtures.ResumeDispatchTests.setUp
    open=fixtures.ResumeDispatchTests.open
    prepare=fixtures.ResumeDispatchTests.prepare
    configured=fixtures.ResumeDispatchTests.configured

    @classmethod
    def setUpClass(cls):tls_fixture.StandbyAuthorizationTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):cls.tls.cleanup()

    def serve(self,kind,rpc):
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.minimum_version=ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(self.cert,self.key)
        server=kind('127.0.0.1',0,context,rpc)
        self.addCleanup(server.close);server.start();server.check();self.last_server=server
        return 'https://127.0.0.1:'+str(server.address[1])+kind.PATH

    def test_two_tls_hops_check_committed_consent_and_reserve_once(self):
        approval,_,intents,check,_,_=self.configured()
        reader=ResumeConsentReader((Path(self.temp.name)/'journal').resolve(),approval,clock=lambda:self.now[0])
        callback=ResumeAuthorizationRPC(reader,'c'*32,'t'*32,'o'*32,clock=lambda:self.now[0])
        callback_url=self.serve(ResumeAuthorizationServer,callback)
        authorize=ResumeAuthorizationClient(approval.account,approval.profile_digest,'c'*32,
            ResumeAuthorizationTransport(callback_url,self.cert.read_text()),clock=lambda:self.now[0])
        target=lambda:dict(account=approval.account,profile_digest=approval.profile_digest,
            runtime_id=approval.runtime_id,maintenance_id=approval.maintenance_id,phase='held')
        reserve=Mock(return_value=None)
        parent=ParentResumeRequests(approval.account,approval.profile_digest,approval.runtime_id,
            't'*32,'o'*32,target,authorize,reserve)
        parent_url=self.serve(ResumeServer,ParentResumeRPC(parent))
        binding=dict(account=approval.account,profile_digest=approval.profile_digest,runtime_id=approval.runtime_id)
        self.last_server.verify_binding(binding)
        with self.assertRaises(ValueError):self.last_server.verify_binding(dict(binding,runtime_id='f'*64))
        transport=ResumeTransport(parent_url,self.cert.read_text())
        client=ResumeClient(approval.account,approval.profile_digest,approval.runtime_id,'t'*32,transport)
        request=Mock(side_effect=client.request);dispatcher=ResumeDispatch(intents,check,request)
        result=dispatcher.dispatch(approval)
        self.assertEqual(result['phase'],'reserved');self.assertFalse(result['execution_started'])
        self.assertEqual(dispatcher.dispatch(approval),result);request.assert_called_once();reserve.assert_called_once()
        body=dict(request.call_args.args[0],operation='status')
        self.assertEqual(client.request(body)['phase'],'reserved');reserve.assert_called_once()
        wrong=ResumeClient(approval.account,approval.profile_digest,approval.runtime_id,'o'*32,transport)
        with self.assertRaises(ValueError):wrong.request(body)

    def test_foreign_request_denied_before_transport(self):
        transport=Mock()
        client=ResumeClient('person-a','a'*64,'b'*64,'t'*32,transport)
        body=dict(operation='resume',nonce='0'*32,account='person-b',profile_digest='a'*64,
            runtime_id='b'*64,plan_fingerprint='c'*64,evidence_digest='d'*64,
            maintenance_id='cycle',approval_id='approval',request_id='request')
        with self.assertRaises(ValueError):client.request(body)
        transport.assert_not_called()

    def test_receipts_bind_scope_nonce_and_false_execution_flags(self):
        body=dict(operation='resume',nonce='0'*32,account='person-a',profile_digest='a'*64,
            runtime_id='b'*64,plan_fingerprint='c'*64,evidence_digest='d'*64,
            maintenance_id='cycle',approval_id='approval',request_id='request')
        good={k:v for k,v in body.items() if k!='operation'}
        good.update(protocol=1,phase='reserved',workers_started=False,cloud_acceptance_verified=False)
        mutations=[dict(nonce='1'*32),dict(runtime_id='e'*64),dict(account='person-b'),
            dict(evidence_digest='f'*64),dict(request_id='different'),dict(protocol=True),
            dict(workers_started=0),dict(cloud_acceptance_verified=True),dict(phase='started'),
            dict(extra='unexpected')]
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                transport=Mock(return_value=json.dumps(dict(good,**mutation)).encode())
                client=ResumeClient('person-a','a'*64,'b'*64,'t'*32,transport)
                with self.assertRaisesRegex(ValueError,'reconcile before retry'):client.request(body)
                transport.assert_called_once()
        ticks=iter((10,16))
        transport=Mock(return_value=json.dumps(good).encode())
        client=ResumeClient('person-a','a'*64,'b'*64,'t'*32,transport,monotonic=lambda:next(ticks))
        with self.assertRaises(ValueError):client.request(body)
        transport.assert_called_once()
