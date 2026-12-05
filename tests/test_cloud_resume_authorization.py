import json
import ssl
import unittest

import test_cloud_resume_reader as fixtures
import test_cloud_standby_authorization as tls_fixture
from cloud_resume_authorization import (ResumeAuthorizationRPC,ResumeAuthorizationClient,
    ResumeAuthorizationServer,ResumeAuthorizationTransport)


class ResumeAuthorizationTests(unittest.TestCase):
    setUp=fixtures.ResumeReaderTests.setUp
    open=fixtures.ResumeReaderTests.open
    prepare=fixtures.ResumeReaderTests.prepare
    configured=fixtures.ResumeReaderTests.configured

    @classmethod
    def setUpClass(cls):tls_fixture.StandbyAuthorizationTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):cls.tls.cleanup()

    def binding(self):
        approval,consent,intents,request,path,reader=self.configured()
        rpc=ResumeAuthorizationRPC(reader,'c'*32,'t'*32,'o'*32,clock=lambda:self.now[0])
        client=ResumeAuthorizationClient(approval.account,approval.profile_digest,'c'*32,rpc.call,clock=lambda:self.now[0])
        return approval,consent,request,rpc,client

    def test_actual_tls_callback_reads_claim_while_dispatch_lock_is_held(self):
        approval,consent,request,rpc,_=self.binding()
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.minimum_version=ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(self.cert,self.key)
        server=ResumeAuthorizationServer('127.0.0.1',0,context,rpc)
        self.addCleanup(server.close);server.start();server.check()
        transport=ResumeAuthorizationTransport('https://127.0.0.1:'+str(server.address[1])+ResumeAuthorizationTransport.PATH,self.cert.read_text())
        client=ResumeAuthorizationClient(approval.account,approval.profile_digest,'c'*32,transport,clock=lambda:self.now[0])
        with self.journal.lock:self.assertTrue(client(request))
        wrong=ResumeAuthorizationClient(approval.account,approval.profile_digest,'o'*32,transport,clock=lambda:self.now[0])
        self.assertFalse(wrong(request))
        self.assertFalse(client(dict(request,account='person-b')))
        consent.revoke(approval.approval_id,actor_id='admin');self.assertFalse(client(request))
        rpc.close();self.assertFalse(client(request))

    def test_digest_nonce_and_expiry_fail_closed(self):
        approval,_,request,rpc,_=self.binding()
        for change in (dict(nonce='f'*32),dict(request_digest='e'*64),dict(allowed=1),dict(checked_at=998)):
            def transport(token,raw):
                response=json.loads(rpc.call(token,raw));response.update(change)
                return json.dumps(response).encode()
            client=ResumeAuthorizationClient(approval.account,approval.profile_digest,'c'*32,transport,clock=lambda:self.now[0])
            self.assertFalse(client(request))
        def expire(token,raw):
            response=rpc.call(token,raw);self.now[0]=1500;return response
        client=ResumeAuthorizationClient(approval.account,approval.profile_digest,'c'*32,expire,clock=lambda:self.now[0])
        self.assertFalse(client(request))

    def test_credentials_must_be_distinct_and_no_standby_packet_accepted(self):
        approval,_,_,request,_,reader=self.configured()
        with self.assertRaises(ValueError):ResumeAuthorizationRPC(reader,'t'*32,'t'*32,'o'*32)
        rpc=ResumeAuthorizationRPC(reader,'c'*32,'t'*32,'o'*32,clock=lambda:self.now[0])
        shortened={k:v for k,v in request.items() if k not in ('maintenance_id','evidence_digest')}
        with self.assertRaises(ValueError):rpc.call('c'*32,json.dumps(dict(operation='check',nonce='0'*32,request=shortened)).encode())
