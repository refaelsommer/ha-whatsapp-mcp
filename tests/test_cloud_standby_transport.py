import http.client
import json
import os
from contextlib import closing
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_account_observation import AccountObservationError
from cloud_observation_server import ObservationServer
from cloud_observation_transport import ObservationTransport
from cloud_standby_request import ParentStandbyRequests, StandbyRequestError
from cloud_standby_transport import StandbyClient, StandbyServer, StandbyTransport
from cloud_standby_dispatch import StandbyDispatch
from cloud_artifact_check import CATALOG, COMPONENTS
from cloud_rollout_journal import RolloutJournal
from cloud_rollout_consent import RolloutConsent
from cloud_rollout_executor import MaintenanceApproval


class StandbyTLSTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.cert=Path(cls.temp.name)/'cert.pem';cls.key=Path(cls.temp.name)/'key.pem'
        fixture=os.environ.get('WA_TEST_TLS_DIRECTORY')
        if fixture:
            for name in ('cert.pem','key.pem'):shutil.copyfile(Path(fixture)/name,Path(cls.temp.name)/name)
        else:
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                '-keyout',str(cls.key),'-out',str(cls.cert),'-subj','/CN=local-test',
                '-addext','subjectAltName=IP:127.0.0.1'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()

    def server(self, role='person-a', authorize=None):
        auth=authorize if authorize is not None else Mock(return_value=True)
        parent=ParentStandbyRequests(role,'a'*64,'c'*32,'o'*32,auth)
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version=ssl.TLSVersion.TLSv1_2;context.load_cert_chain(self.cert,self.key)
        server=StandbyServer('127.0.0.1',0,context,parent)
        self.addCleanup(server.close);server.start();server.check()
        url='https://127.0.0.1:'+str(server.address[1])+StandbyTransport.PATH
        return parent,server,url,auth

    def client(self,url,role='person-a',token='c'*32,profile='a'*64,**kwargs):
        return StandbyClient(role,profile,token,StandbyTransport(url,self.cert.read_text(),**kwargs))

    def request(self,identity,operation='standby'):
        return dict(operation=operation,nonce='0'*32,account=identity['account'],profile_digest='a'*64,
            runtime_id=identity['runtime_id'],request_id='fixture_request',approval_id='fixture_approval',plan_fingerprint='b'*64)

    def test_all_roles_tls_identity_request_hold_status_and_close(self):
        for role in COMPONENTS:
            parent,server,url,auth=self.server(role)
            client=self.client(url,role);identity=client.identity()
            auth.assert_not_called();self.assertFalse(parent.event.is_set())
            request=self.request(identity)
            self.assertEqual(client.request(request)['phase'],'requested')
            self.assertEqual(client.request(request)['phase'],'requested');auth.assert_called_once()
            parent.mark_held();status=client.request(dict(request,operation='status'))
            self.assertEqual(status['phase'],'held');self.assertFalse(status['execution_authorized'])
            server.close()
            with self.assertRaises(StandbyRequestError):client.request(dict(request,operation='status'))
            self.assertTrue(parent.event.is_set())

    def test_observation_token_foreign_accounts_profiles_and_path_are_denied(self):
        parent,server,url,auth=self.server()
        for kwargs in ({'token':'o'*32},{'token':'x'*32},{'role':'person-b'},{'profile':'b'*64}):
            with self.assertRaises(StandbyRequestError):self.client(url,**kwargs).identity()
        with self.assertRaises(StandbyRequestError):self.client(url.replace(StandbyTransport.PATH,ObservationTransport.PATH))
        with self.assertRaises(AccountObservationError):ObservationServer('127.0.0.1',0,server._server.context,parent)
        auth.assert_not_called();self.assertFalse(parent.event.is_set())

    def test_exact_headers_and_wrong_endpoint_never_authorize(self):
        parent,server,url,auth=self.server();identity=self.client(url).identity()
        body=json.dumps(self.request(identity)).encode()
        context=ssl.create_default_context(cadata=self.cert.read_text())
        for route,duplicate in [(ObservationTransport.PATH,False),(StandbyTransport.PATH,True)]:
            conn=http.client.HTTPSConnection('127.0.0.1',server.address[1],context=context,timeout=2)
            try:
                conn.putrequest('POST',route);conn.putheader('Content-Type','application/json')
                conn.putheader('Content-Length',str(len(body)));conn.putheader('Authorization','Bearer '+'c'*32)
                if duplicate:conn.putheader('Authorization','Bearer '+'c'*32)
                conn.endheaders(body);response=conn.getresponse();self.assertEqual(response.status,403);response.read()
            finally:conn.close()
        auth.assert_not_called();self.assertFalse(parent.event.is_set())

    def test_client_requires_identity_and_rejects_foreign_or_extended_requests_before_io(self):
        transport=Mock();client=StandbyClient('person-a','a'*64,'c'*32,transport)
        with self.assertRaises(StandbyRequestError):client.request({})
        transport.assert_not_called()
        parent,server,url,auth=self.server();client=self.client(url);identity=client.identity()
        for changes in ({'account':'person-b'},{'runtime_id':'f'*64},{'operation':'resume'},{'extra':'private'}):
            with self.assertRaises(StandbyRequestError):client.request(dict(self.request(identity),**changes))
        auth.assert_not_called();self.assertFalse(parent.event.is_set())

    def test_parent_replacement_cannot_silently_rebind_client(self):
        first=ParentStandbyRequests('person-a','a'*64,'c'*32,'o'*32,lambda _:True)
        second=ParentStandbyRequests('person-a','a'*64,'c'*32,'o'*32,lambda _:True)
        transport=Mock(side_effect=lambda token,raw:first.call(token,raw))
        client=StandbyClient('person-a','a'*64,'c'*32,transport);identity=client.identity()
        transport.side_effect=lambda token,raw:second.call(token,raw)
        with self.assertRaises(StandbyRequestError):client.identity()
        with self.assertRaises(StandbyRequestError):client.request(self.request(identity))
        self.assertFalse(second.event.is_set())

    def test_ca_and_public_address_checks(self):
        parent,server,url,auth=self.server()
        transport=StandbyTransport(url,self.cert.read_text());transport._context=ssl.create_default_context()
        with self.assertRaises(StandbyRequestError):StandbyClient('person-a','a'*64,'c'*32,transport).identity()
        for host in ('8.8.8.8','0.0.0.0','224.0.0.1','example.com'):
            with self.assertRaises(StandbyRequestError):StandbyTransport('https://'+host+StandbyTransport.PATH,self.cert.read_text())
        auth.assert_not_called()

    def test_lost_response_is_reconciled_by_status_without_repeating_authorization(self):
        release=threading.Event();self.addCleanup(release.set)
        auth=Mock(side_effect=lambda _:(release.wait(1) and True))
        parent,server,url,_=self.server(authorize=auth)
        client=self.client(url,timeout=.1);identity=client.identity();request=self.request(identity)
        try:
            with self.assertRaises(StandbyRequestError):client.request(request)
        finally:release.set()
        recovery=self.client(url);self.assertEqual(recovery.identity()['runtime_id'],identity['runtime_id'])
        self.assertEqual(recovery.request(dict(request,operation='status'))['phase'],'requested')
        auth.assert_called_once();self.assertTrue(parent.event.is_set())

    def test_real_journal_dispatch_commits_before_tls_and_does_not_resend(self):
        with tempfile.TemporaryDirectory() as directory:
            bundles=json.loads(CATALOG.read_text())['bundles']
            snapshot=dict(target_bundle=bundles[-1]['id'],components={r:dict(installed_version=bundles[0]['components'][r]['version'],
                store_version=bundles[-1]['components'][r]['version'],available=True) for r in COMPONENTS})
            bindings={r:dict(slug='fixture_'+r,configuration_digest=str(i)*64) for i,r in enumerate(COMPONENTS)}
            journal=RolloutJournal(Path(directory)/'journal',snapshot,bindings,'arm64')
            try:
                approval=MaintenanceApproval('fixture',journal.fingerprint,'recovery',900,1500,True)
                consent=RolloutConsent(journal,clock=lambda:1000);consent.record(approval,actor_id='owner')
                def authorize(value):
                    import sqlite3
                    with closing(sqlite3.connect(Path(directory)/'journal/rollout.sqlite3')) as db, db:
                        row=db.execute('SELECT phase FROM standby_intents WHERE request_id=?',(value['request_id'],)).fetchone()
                    return row==('claimed',)
                parent,server,url,_=self.server(authorize=authorize);client=self.client(url)
                identity=client.identity()
                dispatcher=StandbyDispatch(journal,approval,consent,'person-a','a'*64,identity['runtime_id'],client.request)
                self.assertEqual(dispatcher.dispatch()['phase'],'requested')
                self.assertEqual(dispatcher.dispatch()['result'],'standby_intent_exists')
                parent.mark_held();self.assertEqual(dispatcher.reconcile()['phase'],'held')
                consent.revoke(approval.approval_id,actor_id='owner')
                self.assertTrue(dispatcher.reconcile()['observed_now'])
            finally:journal.close()

    def test_forged_authority_nonce_and_late_identity_rejected(self):
        parent=ParentStandbyRequests('person-a','a'*64,'c'*32,'o'*32,lambda _:True)
        for changes in ({'nonce':'f'*32},{'execution_authorized':True},{'protocol':True},{'extra':'private'}):
            def transport(token,raw):return json.dumps(dict(json.loads(parent.call(token,raw)),**changes)).encode()
            with self.assertRaises(StandbyRequestError):StandbyClient('person-a','a'*64,'c'*32,transport).identity()
        client=StandbyClient('person-a','a'*64,'c'*32,parent.call)
        with patch('cloud_standby_transport.time.monotonic',side_effect=[1,7]):
            with self.assertRaises(StandbyRequestError):client.identity()


    def test_bootstrap_reads_all_private_parent_identities_without_standby(self):
        from cloud_standby_bootstrap import bind_standby_parents
        clients={};parents={};auths={}
        for role in COMPONENTS:
            parent,_,url,auth=self.server(role)
            clients[role]=self.client(url,role);parents[role]=parent;auths[role]=auth
        bindings=bind_standby_parents(clients)
        self.assertEqual(set(bindings),set(COMPONENTS))
        for role in COMPONENTS:
            self.assertEqual(bindings[role]['profile_digest'],'a'*64)
            self.assertEqual(bindings[role]['runtime_id'],clients[role]._runtime)
            self.assertEqual(bindings[role]['request'],clients[role].request)
            auths[role].assert_not_called();self.assertFalse(parents[role].event.is_set())

    def test_explicit_replacement_identity_keeps_old_pin_and_never_requests_standby(self):
        for role in COMPONENTS:
            auth=Mock(return_value=True)
            old=ParentStandbyRequests(role,'a'*64,'c'*32,'o'*32,auth)
            new=ParentStandbyRequests(role,'b'*64,'c'*32,'o'*32,auth)
            current=[old];operations=[]
            def transport(token,raw):
                operations.append(json.loads(raw)['operation']);return current[0].call(token,raw)
            client=StandbyClient(role,'a'*64,'c'*32,transport)
            original=client.identity()['runtime_id'];current[0]=new
            replacement=client.inspect_replacement(previous_runtime=original,target_profile='b'*64)
            self.assertEqual(client._runtime,original)
            self.assertIs(replacement._transport,client._transport)
            self.assertEqual(replacement.account,role);self.assertEqual(replacement.profile,'b'*64)
            self.assertNotEqual(replacement._runtime,original)
            self.assertEqual(operations,['identity','identity','identity'])
            with self.assertRaises(StandbyRequestError):client.identity()
            auth.assert_not_called();self.assertFalse(old.event.is_set());self.assertFalse(new.event.is_set())

    def test_replacement_rejects_unbound_old_identity_same_boot_and_mid_read_restart(self):
        old=ParentStandbyRequests('person-a','a'*64,'c'*32,'o'*32,lambda _:True)
        current=[old];calls=[]
        def transport(token,raw):calls.append(raw);return current[0].call(token,raw)
        client=StandbyClient('person-a','a'*64,'c'*32,transport)
        with self.assertRaises(StandbyRequestError):
            client.inspect_replacement(previous_runtime='a'*64,target_profile='b'*64)
        self.assertFalse(calls)
        original=client.identity()['runtime_id']
        for previous,profile in (('f'*64,'b'*64),(original,'invalid')):
            count=len(calls)
            with self.assertRaises(StandbyRequestError):client.inspect_replacement(previous_runtime=previous,target_profile=profile)
            self.assertEqual(len(calls),count)
        with self.assertRaises(StandbyRequestError):client.inspect_replacement(previous_runtime=original,target_profile='a'*64)
        new=ParentStandbyRequests('person-a','b'*64,'c'*32,'o'*32,lambda _:True)
        newer=ParentStandbyRequests('person-a','b'*64,'c'*32,'o'*32,lambda _:True)
        count=[0]
        def changing(token,raw):
            count[0]+=1;return (new if count[0]==1 else newer).call(token,raw)
        client._transport=changing
        with self.assertRaisesRegex(StandbyRequestError,'^Replacement parent identity unavailable or changed$'):
            client.inspect_replacement(previous_runtime=original,target_profile='b'*64)
        self.assertEqual(client._runtime,original)

    def test_bootstrap_validates_complete_role_mapping_before_any_read(self):
        from cloud_standby_bootstrap import bind_standby_parents
        transports={role:Mock() for role in COMPONENTS}
        clients={role:StandbyClient(role,'a'*64,'c'*32,transports[role]) for role in COMPONENTS}
        for invalid in ({},dict(clients,**{'person-b':clients['person-a']}),dict(clients,extra=clients['gateway'])):
            with self.assertRaises(StandbyRequestError):bind_standby_parents(invalid)
        for transport in transports.values():transport.assert_not_called()

    def test_bootstrap_failure_never_returns_partial_bindings_or_writes(self):
        from cloud_standby_bootstrap import bind_standby_parents
        clients={};parents=[];auths=[]
        for role in COMPONENTS:
            parent,_,url,auth=self.server(role);parents.append(parent);auths.append(auth)
            clients[role]=self.client(url,role,token='x'*32 if role=='person-b' else 'c'*32)
        with self.assertRaises(StandbyRequestError):bind_standby_parents(clients)
        for parent,auth in zip(parents,auths):
            auth.assert_not_called();self.assertFalse(parent.event.is_set())
        self.assertIsNone(clients['gateway']._runtime)
