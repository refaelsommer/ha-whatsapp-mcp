import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_artifact_check import CATALOG, COMPONENTS
from cloud_rollout_journal import RolloutJournal,canonical
from cloud_rollout_executor import MaintenanceApproval
from cloud_rollout_consent import RolloutConsent
from cloud_standby_consent import StandbyConsentReader
from cloud_standby_callbacks import StandbyCallbacks
from cloud_standby_dispatch import StandbyDispatch
from cloud_standby_request import ParentStandbyRequests
from cloud_standby_transport import StandbyServer,StandbyTransport,StandbyClient
from cloud_standby_authorization import (StandbyAuthorizationRPC,StandbyAuthorizationClient,
    StandbyAuthorizationServer,StandbyAuthorizationTransport,StandbyAuthorizationError)


class StandbyAuthorizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tls=tempfile.TemporaryDirectory();cls.cert=Path(cls.tls.name)/'cert.pem';cls.key=Path(cls.tls.name)/'key.pem'
        fixture=os.environ.get('WA_TEST_TLS_DIRECTORY')
        if fixture:
            for name in ('cert.pem','key.pem'):shutil.copyfile(Path(fixture)/name,Path(cls.tls.name)/name)
        else:
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                '-keyout',str(cls.key),'-out',str(cls.cert),'-subj','/CN=local-test',
                '-addext','subjectAltName=IP:127.0.0.1'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

    @classmethod
    def tearDownClass(cls):cls.tls.cleanup()

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.directory=Path(self.temp.name).resolve()/'journal'
        bundles=json.loads(CATALOG.read_text())['bundles']
        snapshot=dict(target_bundle=bundles[-1]['id'],components={r:dict(installed_version=bundles[0]['components'][r]['version'],
            store_version=bundles[-1]['components'][r]['version'],available=True) for r in COMPONENTS})
        bindings={r:dict(slug='fixture_'+r,configuration_digest=str(i)*64) for i,r in enumerate(COMPONENTS)}
        self.journal=RolloutJournal(self.directory,snapshot,bindings,'arm64');self.addCleanup(self.journal.close)
        self.now=1000;self.approval=MaintenanceApproval('approval',self.journal.fingerprint,'recovery',900,1500,True)
        self.consent=RolloutConsent(self.journal,clock=lambda:self.now);self.consent.record(self.approval,actor_id='owner')
        self.request=dict(account='person-a',profile_digest='a'*64,runtime_id='b'*64,
            request_id='standby_fixture',approval_id='approval',plan_fingerprint=self.journal.fingerprint)
        StandbyDispatch(self.journal,self.approval,self.consent,'person-a','a'*64,'b'*64,lambda _:None)
        with self.journal.db:self.journal.db.execute('INSERT INTO standby_intents VALUES (?,?,?,?,?)',
            ('standby_fixture','person-a','b'*64,canonical(self.request),'claimed'))
        self.reader=self.make_reader('person-a','b'*64)
        self.rpc=self.make_rpc(self.reader)
        self.client=StandbyAuthorizationClient('person-a','a'*64,'d'*32,self.rpc.call,clock=lambda:self.now)

    def make_reader(self,role,runtime):
        return StandbyConsentReader(self.directory,self.approval,role,'a'*64,runtime,clock=lambda:self.now)

    def make_rpc(self,reader):
        return StandbyAuthorizationRPC(reader,'d'*32,'c'*32,'o'*32,clock=lambda:self.now)

    def serve(self,kind,rpc):
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.minimum_version=ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(self.cert,self.key)
        server=kind('127.0.0.1',0,context,rpc);self.addCleanup(server.close);server.start();server.check()
        return server,'https://127.0.0.1:'+str(server.address[1])+kind.PATH

    def test_nested_real_tls_dispatch_and_authorization_for_all_roles_without_deadlock(self):
        with self.journal.db:self.journal.db.execute('DELETE FROM standby_intents')
        for role in COMPONENTS:
            provider=None
            parent=ParentStandbyRequests(role,'a'*64,'c'*32,'o'*32,lambda body:provider(body) if provider else False)
            parent_server,url=self.serve(StandbyServer,parent)
            client=StandbyClient(role,'a'*64,'c'*32,StandbyTransport(url,self.cert.read_text()))
            identity=client.identity();reader=self.make_reader(role,identity['runtime_id'])
            server,callback_url=self.serve(StandbyAuthorizationServer,self.make_rpc(reader))
            provider=StandbyAuthorizationClient(role,'a'*64,'d'*32,
                StandbyAuthorizationTransport(callback_url,self.cert.read_text()),clock=lambda:self.now)
            sender=StandbyDispatch(self.journal,self.approval,self.consent,role,'a'*64,identity['runtime_id'],client.request)
            self.assertEqual(sender.dispatch()['phase'],'requested');self.assertTrue(parent.event.is_set())
            self.assertEqual(sender.dispatch()['result'],'standby_intent_exists')
            parent.mark_held();self.assertEqual(sender.reconcile()['phase'],'held')
            server.close();parent_server.close()

    def test_independent_credentials_and_exact_packet_scope(self):
        packet=canonical(dict(operation='check',nonce='0'*32,request=self.request)).encode()
        self.assertTrue(self.client(self.request))
        for token in ('c'*32,'o'*32,'x'*32):
            with self.assertRaises(StandbyAuthorizationError):self.rpc.call(token,packet)
        for changes in ({'account':'person-b'},{'runtime_id':'c'*64},{'approval_id':'other'},{'plan_fingerprint':'c'*64}):
            self.assertFalse(self.client(dict(self.request,**changes)))
        for token in ('c'*32,'o'*32):
            with self.assertRaises(StandbyAuthorizationError):StandbyAuthorizationRPC(self.reader,token,'c'*32,'o'*32)
        for changes in ({'operation':'approve'},{'extra':True},{'nonce':'bad'}):
            malformed=dict(operation='check',nonce='0'*32,request=self.request);malformed.update(changes)
            with self.assertRaises(StandbyAuthorizationError):self.rpc.call('d'*32,canonical(malformed).encode())

    def test_current_consent_uncertainty_and_missing_intent_are_not_cached(self):
        self.assertTrue(self.client(self.request))
        self.assertFalse(self.client(dict(self.request,request_id='other')))
        with self.journal.db:self.journal.db.execute("UPDATE standby_intents SET phase='unknown'")
        self.assertFalse(self.client(self.request))
        with self.journal.db:self.journal.db.execute("UPDATE standby_intents SET phase='claimed'")
        self.consent.revoke('approval',actor_id='owner');self.assertFalse(self.client(self.request))

    def test_expiry_is_checked_after_network_response_arrival(self):
        def delayed(token,body):
            reply=self.rpc.call(token,body);self.now=1500;return reply
        client=StandbyAuthorizationClient('person-a','a'*64,'d'*32,delayed,clock=lambda:self.now)
        self.now=1499.5;self.assertFalse(client(self.request))

    def test_replayed_forged_stale_or_future_responses_are_denied(self):
        captured=[]
        def remember(token,body):
            reply=self.rpc.call(token,body);captured.append(reply);return reply
        client=StandbyAuthorizationClient('person-a','a'*64,'d'*32,remember,clock=lambda:self.now)
        self.assertTrue(client(self.request))
        replay=StandbyAuthorizationClient('person-a','a'*64,'d'*32,lambda *_:captured[0],clock=lambda:self.now)
        self.assertFalse(replay(self.request))
        for changes in ({'request_digest':'f'*64},{'protocol':True},{'allowed':1},{'extra':True},
                        {'checked_at':998},{'checked_at':1001},{'expires_at':1000}):
            def forged(token,raw):return canonical(dict(json.loads(self.rpc.call(token,raw)),**changes)).encode()
            client=StandbyAuthorizationClient('person-a','a'*64,'d'*32,forged,clock=lambda:self.now)
            self.assertFalse(client(self.request))

    def test_late_or_clock_regressing_client_and_closed_rpc_deny(self):
        ticks=iter([0,2])
        client=StandbyAuthorizationClient('person-a','a'*64,'d'*32,self.rpc.call,clock=lambda:self.now,monotonic=lambda:next(ticks))
        self.assertFalse(client(self.request))
        clock=iter([1000,999])
        client=StandbyAuthorizationClient('person-a','a'*64,'d'*32,self.rpc.call,clock=lambda:next(clock))
        self.assertFalse(client(self.request))
        self.rpc.close();self.assertFalse(self.client(self.request))

    def test_close_during_reader_check_does_not_return_an_allow_result(self):
        def closing(_,request):self.rpc.close();return True
        with patch.object(StandbyConsentReader,'__call__',closing):self.assertFalse(self.client(self.request))

    def test_callback_transport_is_private_exact_and_bounded(self):
        server,url=self.serve(StandbyAuthorizationServer,self.rpc)
        transport=StandbyAuthorizationTransport(url,self.cert.read_text())
        client=StandbyAuthorizationClient('person-a','a'*64,'d'*32,transport,clock=lambda:self.now)
        self.assertTrue(client(self.request))
        for timeout in (0,True,1.1):
            with self.assertRaises(StandbyAuthorizationError):StandbyAuthorizationTransport(url,self.cert.read_text(),timeout=timeout)
        with self.assertRaises(ValueError):StandbyAuthorizationTransport(url.replace('/internal/standby-consent','/internal/parent-standby'),self.cert.read_text())
        transport._context=ssl.create_default_context();self.assertFalse(client(self.request))
        server.close();self.assertFalse(client(self.request))

    def test_generated_parent_clients_import_without_operator_journal_modules(self):
        from prepare_cloud_account_candidate import prepare
        from prepare_cloud_gateway_candidate import prepare_gateway
        repo=Path(__file__).parents[1]
        with tempfile.TemporaryDirectory() as directory:
            for role in ('a','b','gateway'):
                output=Path(directory)/role
                if role=='gateway':prepare_gateway(repo,output);module_dir=output
                else:prepare(repo,output,role,'a'*40);module_dir=output/'cloud_media'
                code="import sys;sys.path.insert(0,"+repr(str(module_dir))+");from cloud_standby_authorization import StandbyAuthorizationClient;assert 'cloud_rollout_journal' not in sys.modules;assert 'cloud_standby_consent' not in sys.modules"
                subprocess.run([sys.executable,'-I','-c',code],check=True,capture_output=True,timeout=10)

    def callback_group(self):
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.minimum_version=ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(self.cert,self.key)
        parents={role:dict(profile_digest='a'*64,runtime_id='bcd'[i]*64,request=Mock()) for i,role in enumerate(COMPONENTS)}
        bindings={role:dict(host='127.0.0.1',port=0,tls_context=context,callback_token='def'[i]*32,
            parent_control_token='c'*32,observation_token='o'*32) for i,role in enumerate(COMPONENTS)}
        return StandbyCallbacks(self.directory,self.approval,parents,bindings,clock=lambda:self.now),parents,bindings

    def test_callback_group_owns_all_roles_and_does_not_call_parent_providers(self):
        group,parents,bindings=self.callback_group();self.addCleanup(group.close)
        with self.assertRaises(ValueError):group.check()
        group.start();group.check()
        with self.journal.db:self.journal.db.execute('DELETE FROM standby_intents')
        for role,_,server in group._servers:
            body=dict(self.request,account=role,runtime_id=parents[role]['runtime_id'],request_id='request_'+role)
            with self.journal.db:self.journal.db.execute('INSERT INTO standby_intents VALUES (?,?,?,?,?)',
                (body['request_id'],role,body['runtime_id'],canonical(body),'claimed'))
            url='https://127.0.0.1:'+str(server.address[1])+StandbyAuthorizationTransport.PATH
            client=StandbyAuthorizationClient(role,'a'*64,bindings[role]['callback_token'],
                StandbyAuthorizationTransport(url,self.cert.read_text()),clock=lambda:self.now)
            self.assertTrue(client(body));parents[role]['request'].assert_not_called()
        group.close();group.close()
        with self.assertRaises(ValueError):group.start()
        with self.assertRaises(ValueError):group.check()


    def test_callback_handoff_retains_listener_and_requires_new_committed_intent(self):
        group,parents,bindings=self.callback_group();self.addCleanup(group.close)
        role='person-a';transport=Mock()
        original=StandbyClient(role,'a'*64,'c'*32,transport);original._runtime='b'*64
        group._parents[role]['request']=original.request
        group.start();server=group._servers[0][2];address=server.address
        replacement=StandbyClient(role,'f'*64,'c'*32,transport);replacement._runtime='e'*64
        group.replace_parent(replacement,previous_runtime='b'*64)
        self.assertEqual(server.address,address);group.check()
        rpc=group._servers[0][1]
        old_client=StandbyAuthorizationClient(role,'a'*64,bindings[role]['callback_token'],rpc.call,clock=lambda:self.now)
        self.assertFalse(old_client(self.request))
        body=dict(self.request,profile_digest='f'*64,runtime_id='e'*64,request_id='replacement')
        client=StandbyAuthorizationClient(role,'f'*64,bindings[role]['callback_token'],rpc.call,clock=lambda:self.now)
        self.assertFalse(client(body))
        with self.journal.db:self.journal.db.execute('INSERT INTO standby_intents VALUES (?,?,?,?,?)',
            ('replacement',role,'e'*64,canonical(body),'claimed'))
        self.assertTrue(client(body))
        self.consent.revoke(self.approval.approval_id,actor_id='owner')
        self.assertFalse(client(body));transport.assert_not_called()
        with self.assertRaises(ValueError):group.replace_parent(replacement,previous_runtime='b'*64)

    def test_callback_reader_swap_rejects_foreign_scope_and_discards_inflight_result(self):
        replacement=self.make_reader('person-a','e'*64)
        with self.assertRaises(StandbyAuthorizationError):self.rpc.replace_reader('b'*64,self.make_reader('person-b','e'*64))
        with self.assertRaises(StandbyAuthorizationError):self.rpc.replace_reader('wrong',replacement)
        other=MaintenanceApproval('other',self.journal.fingerprint,'recovery',900,1500,True)
        foreign=StandbyConsentReader(self.directory,other,'person-a','a'*64,'e'*64,clock=lambda:self.now)
        with self.assertRaises(StandbyAuthorizationError):self.rpc.replace_reader('b'*64,foreign)
        entered=threading.Event();release=threading.Event();result=[]
        self.addCleanup(release.set)
        def delayed(reader,request):
            entered.set();release.wait(3);return True
        with patch.object(StandbyConsentReader,'__call__',delayed):
            worker=threading.Thread(target=lambda:result.append(self.client(self.request)))
            worker.start();self.assertTrue(entered.wait(3))
            self.rpc.replace_reader('b'*64,replacement);release.set();worker.join(3)
            self.assertFalse(worker.is_alive());self.assertEqual(result,[False])
        self.rpc.close()
        with self.assertRaises(StandbyAuthorizationError):self.rpc.replace_reader('e'*64,self.reader)

    def test_prepared_replacement_dispatch_roundtrip_all_roles_without_duplicate_request(self):
        from cloud_backup_operation import ApprovedBackupOperation
        from cloud_approved_recovery import ApprovedRecoveryCollection
        from cloud_operator_inspection_config import RolloutPhaseInspection
        from test_cloud_rollout_executor import FakeHA
        group,_,bindings=self.callback_group();self.addCleanup(group.close)
        current={};clients={};authorizers={};operations={r:[] for r in COMPONENTS}
        for role in COMPONENTS:
            current[role]=ParentStandbyRequests(role,'a'*64,'c'*32,'o'*32,
                lambda body,r=role:authorizers[r](body))
            def transport(token,raw,r=role):
                operations[r].append(json.loads(raw)['operation']);return current[r].call(token,raw)
            clients[role]=StandbyClient(role,'a'*64,'c'*32,transport)
            identity=clients[role].identity()
            group._parents[role]=dict(profile_digest='a'*64,runtime_id=identity['runtime_id'],request=clients[role].request)
        group.start();urls={r:'https://127.0.0.1:'+str(s.address[1])+StandbyAuthorizationTransport.PATH for r,_,s in group._servers}
        def authorize(role,profile):
            return StandbyAuthorizationClient(role,profile,bindings[role]['callback_token'],
                StandbyAuthorizationTransport(urls[role],self.cert.read_text()),clock=lambda:self.now)
        with self.journal.db:self.journal.db.execute('DELETE FROM standby_intents')
        source=object.__new__(ApprovedRecoveryCollection);source._dispatches={}
        for role in COMPONENTS:
            authorizers[role]=authorize(role,'a'*64);client=clients[role]
            sender=StandbyDispatch(self.journal,self.approval,self.consent,role,'a'*64,client._runtime,client.request)
            self.assertEqual(sender.dispatch()['phase'],'requested')
            current[role].mark_held();self.assertEqual(sender.reconcile()['phase'],'held')
            source._dispatches[role]=sender
        backup=object.__new__(ApprovedBackupOperation)
        backup.source=source;backup.consent=self.consent;backup.approval=self.approval
        backup.private_record=Mock(return_value={'private':'previously verified fixture backup'})
        # This test isolates the real identity/callback/dispatch composition.
        # Image and archive verification have their own provider tests.
        inspection=object.__new__(RolloutPhaseInspection);inspection._journal=self.journal
        inspection._before=dict(expected_profiles=dict.fromkeys(COMPONENTS,'a'*64))
        inspection._after=dict(expected_profiles=dict.fromkeys(COMPONENTS,'b'*64))
        evidence=dict(backup_metadata_continuity_verified=True,backup_maintenance_baseline_matched=True,
            reviewed_configuration_preserved=True,execution_authorized=False)
        backend=FakeHA(self.journal,[self.now])
        with patch.object(inspection,'inspect_backup_continuity',return_value=evidence):
            for role in COMPONENTS:
                slug=self.journal.spec['bindings'][role]['slug']
                self.journal.claim(role,backend.observe(slug)['observation'])
                self.journal.record_job(role,'replacement_'+role)
                self.journal.record_result(role,'replacement_'+role,'succeeded')
                current[role]=ParentStandbyRequests(role,'b'*64,'c'*32,'o'*32,
                    lambda body,r=role:authorizers[r](body))
                authorizers[role]=authorize(role,'b'*64)
                sender=inspection.prepare_replacement_standby(backup,clients[role],group,'fixture-token')
                self.assertFalse(current[role].event.is_set());self.assertIsNone(sender._row())
                self.assertEqual(sender.dispatch()['phase'],'requested')
                self.assertEqual(sender.dispatch()['result'],'standby_intent_exists')
                self.assertEqual(operations[role].count('standby'),2)  # Original plus replacement, once each.
                current[role].mark_held();self.assertEqual(sender.reconcile()['phase'],'held')
                self.assertEqual(sender.observe_approved_hold()['runtime_id'],sender.runtime)
                backend.current[role]=self.journal.expected[role]['after']
                self.journal.verify(role,backend.observe(slug)['observation'])
        self.consent.revoke(self.approval.approval_id,actor_id='owner')
        with self.assertRaises(ValueError):sender.observe_approved_hold()

    def test_callback_group_partial_startup_is_still_owned_until_closed(self):
        group,_,_=self.callback_group();servers=[Mock(),Mock()]
        servers[1].start.side_effect=RuntimeError('fixture bind failure')
        with patch('cloud_standby_callbacks.StandbyAuthorizationServer',side_effect=servers):
            with self.assertRaises(ValueError):group.start()
        self.assertEqual(len(group._servers),2)
        with self.assertRaises(ValueError):group.check()
        group.close()
        for server in servers:server.close.assert_called_once()
        self.assertIsNotNone(self.journal.db)

    def test_callback_group_failed_close_attempts_every_listener_and_keeps_ownership(self):
        group,_,_=self.callback_group();servers=[Mock(),Mock(),Mock()]
        with patch('cloud_standby_callbacks.StandbyAuthorizationServer',side_effect=servers):group.start()
        servers[1].close.side_effect=RuntimeError('fixture close uncertainty')
        with self.assertRaises(ValueError):group.close()
        for _,rpc,server in group._servers:
            server.close.assert_called_once();self.assertTrue(rpc._closed.is_set())
        self.assertEqual(group._phase,'failed');self.assertEqual(len(group._servers),3)
        servers[1].close.side_effect=None;group.close();self.assertEqual(group._phase,'closed')

    def test_callback_group_copies_bindings_and_rejects_shared_callback_credentials(self):
        group,parents,bindings=self.callback_group()
        bindings['person-a']['callback_token']='forged';parents['person-a']['runtime_id']='forged'
        self.assertEqual(group._bindings['person-a']['callback_token'],'d'*32)
        self.assertEqual(group._parents['person-a']['runtime_id'],'b'*64)
        _,parents,bindings=self.callback_group()
        bindings['person-b']['callback_token']=bindings['person-a']['callback_token']
        with self.assertRaises(ValueError):StandbyCallbacks(self.directory,self.approval,parents,bindings)
        bindings['person-a']['actor_id']='forged'
        with self.assertRaises(ValueError):StandbyCallbacks(self.directory,self.approval,parents,bindings)

    def test_invalid_parent_request_never_calls_transport(self):
        transport=Mock();client=StandbyAuthorizationClient('person-a','a'*64,'d'*32,transport,clock=lambda:self.now)
        for request in ({},dict(self.request,extra=True),dict(self.request,account='person-b'),dict(self.request,profile_digest='f'*64)):
            self.assertFalse(client(request))
        transport.assert_not_called()
