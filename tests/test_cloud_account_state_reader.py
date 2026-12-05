import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_account_state_reader import AccountStateReader
from cloud_account_observation import AccountObservationRPC, AccountObservationClient, AccountObservationError
from cloud_maintenance_gate import MaintenanceGate
from cloud_protected_inventory import FEATURES
from cloud_protected_files import fingerprint_files


def setUpModule():
    if os.environ.get('WA_REQUIRE_ACCOUNT_READER_NATIVE') == '1' and (sys.platform != 'linux' or os.geteuid() != 0):
        raise RuntimeError('Native account reader tests require Linux root; skips are not acceptance')


class ReaderBindingTests(unittest.TestCase):
    def test_profile_bound_to_account_artifact_and_inventory(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve(); data=root/'data';data.mkdir(mode=0o700)
            gate=MaintenanceGate(root/'gate','person-a',initialize=True)
            try:
                features=dict.fromkeys(FEATURES,False)
                def reader(artifact='a'*64):
                    return AccountStateReader('person-a',data,features,artifact,b'k'*32,gate,root_owner=os.getuid())
                first=reader();self.assertEqual(first.profile_digest,reader().profile_digest)
                self.assertNotEqual(first.profile_digest,reader('b'*64).profile_digest)
                features['tls']=True
                self.assertNotEqual(first.profile_digest,reader().profile_digest)
                with self.assertRaises(AttributeError):first.profile_digest='c'*64
                with self.assertRaises(AccountObservationError):
                    AccountStateReader('person-b',data,features,'a'*64,b'k'*32,gate,root_owner=os.getuid())
            finally:gate.close()


@unittest.skipUnless(os.geteuid()==0,'Real source inventory requires container UID 0 and 65532')
class AccountStateReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.data=self.root/'data';self.data.mkdir(mode=0o700)
        self.options=self.data/'options.json';self.options.write_text('{"private":"fixture-secret"}');self.options.chmod(0o600)
        self.gate=MaintenanceGate(self.root/'gate','person-a',initialize=True);self.addCleanup(self.gate.close)
        self.features=dict.fromkeys(FEATURES,False)
        self.reader=self.make_reader()

    def make_reader(self,**kwargs):
        return AccountStateReader('person-a',self.data,self.features,'a'*64,b'k'*32,self.gate,root_owner=0,**kwargs)

    def test_real_files_gate_and_protocol_redaction(self):
        rpc=AccountObservationRPC('person-a',self.reader.profile_digest,'t'*32,self.reader)
        result=AccountObservationClient('person-a',self.reader.profile_digest,'t'*32,rpc.call).observe()
        self.assertEqual(result['protocol'],5)
        self.assertEqual(result['maintenance'],dict(phase='held',active=0,supervision_active=0,unknown=0,completed=0))
        self.assertEqual(len(result['protected_state_digest']),64)
        self.assertNotIn('fixture-secret',json.dumps(result));self.assertNotIn('configuration_digest',result)
        self.assertFalse(result['snapshot_complete']);self.assertFalse(result['execution_authorized'])
        self.assertEqual(self.reader(),self.reader())
        self.assertEqual(self.options.read_text(),'{"private":"fixture-secret"}')

    def test_artifact_only_change_preserves_material_but_not_authenticated_profile(self):
        before=self.reader()
        upgraded=AccountStateReader('person-a',self.data,self.features,'b'*64,b'k'*32,self.gate,root_owner=0)
        self.assertNotEqual(self.reader.profile_digest,upgraded.profile_digest)
        self.assertEqual(self.reader.inventory_digest,upgraded.inventory_digest)
        self.assertEqual(before['protected_state_digest'],upgraded()['protected_state_digest'])
        rpc=AccountObservationRPC('person-a',upgraded.profile_digest,'t'*32,upgraded)
        stale=AccountObservationClient('person-a',self.reader.profile_digest,'t'*32,rpc.call)
        with self.assertRaises(AccountObservationError):stale.observe()
        current=AccountObservationClient('person-a',upgraded.profile_digest,'t'*32,rpc.call)
        self.assertEqual(current.observe()['protected_state_digest'],before['protected_state_digest'])
        changed=AccountStateReader('person-a',self.data,self.features,'b'*64,b'k'*32,self.gate,
            root_owner=0,traversable_directories=True)
        self.assertNotEqual(upgraded.inventory_digest,changed.inventory_digest)
        self.assertNotEqual(upgraded()['protected_state_digest'],changed()['protected_state_digest'])

    def test_person_b_and_gateway_have_distinct_bound_profiles(self):
        digests = {self.reader()['protected_state_digest']}
        for account,features in (('person-b',self.features),('gateway',{})):
            data=self.root/account;data.mkdir(mode=0o700)
            options=data/'options.json';options.write_bytes(self.options.read_bytes());options.chmod(0o600)
            gate=MaintenanceGate(self.root/(account+'-gate'),account,initialize=True)
            try:
                reader=AccountStateReader(account,data,features,'a'*64,b'k'*32,gate,root_owner=0)
                rpc=AccountObservationRPC(account,reader.profile_digest,'t'*32,reader)
                result=AccountObservationClient(account,reader.profile_digest,'t'*32,rpc.call).observe()
                self.assertEqual(result['account'],account)
                self.assertEqual(result['maintenance']['phase'],'held')
                self.assertNotIn(result['protected_state_digest'],digests)
                digests.add(result['protected_state_digest'])
            finally:gate.close()
        self.assertEqual(len(digests),3)

    def test_changed_bytes_mode_optional_presence_and_key_change_digest(self):
        before=self.reader()['protected_state_digest']
        self.options.write_text('{"private":"changed"}')
        changed=self.reader()['protected_state_digest'];self.assertNotEqual(before,changed)
        self.options.chmod(0o400)
        mode=self.reader()['protected_state_digest'];self.assertNotEqual(changed,mode)
        aliases=self.data/'slack-watch-chats.json';aliases.write_text('{}');aliases.chmod(0o600);os.chown(aliases,65532,65532)
        self.assertNotEqual(mode,self.reader()['protected_state_digest'])
        other=AccountStateReader('person-a',self.data,self.features,'a'*64,b'z'*32,self.gate,root_owner=0)
        self.assertNotEqual(other()['protected_state_digest'],self.reader()['protected_state_digest'])

    def test_optional_backend_health_material_is_private_and_fingerprinted(self):
        before=self.reader()['protected_state_digest']
        directory=self.data/'cloud-operator-health';directory.mkdir(mode=0o700)
        os.chown(directory,65532,65532)
        for name in ('health.json','tls-cert.pem','tls-key.pem'):
            path=directory/name;path.write_text('PRIVATE-'+name);path.chmod(0o600);os.chown(path,65532,65532)
            result=self.reader()
            self.assertNotEqual(before,result['protected_state_digest'])
            self.assertNotIn('PRIVATE',json.dumps(result))
            before=result['protected_state_digest']
        key=directory/'tls-key.pem';key.write_text('PRIVATE-replaced')
        changed=self.reader()['protected_state_digest'];self.assertNotEqual(before,changed)
        os.chown(key,0,0)
        with self.assertRaises(AccountObservationError):self.reader()
        os.chown(key,65532,65532);key.unlink()
        self.assertNotEqual(changed,self.reader()['protected_state_digest'])

    def test_missing_required_links_and_wrong_owner_rejected(self):
        self.options.unlink()
        with self.assertRaises(AccountObservationError):self.reader()
        self.options.write_text('{}');self.options.chmod(0o600);os.chown(self.options,65532,65532)
        with self.assertRaises(AccountObservationError):self.reader()
        os.chown(self.options,0,0);os.link(self.options,self.data/'linked')
        with self.assertRaises(AccountObservationError):self.reader()
        self.options.unlink();self.options.symlink_to('linked')
        with self.assertRaises(AccountObservationError):self.reader()

    def test_root_replacement_and_closed_gate_rejected(self):
        self.data.rename(self.root/'old');self.data.mkdir(mode=0o700)
        self.options.write_text('{}');self.options.chmod(0o600)
        with self.assertRaises(AccountObservationError):self.reader()
        reader=self.make_reader();self.gate.close()
        with self.assertRaises(AccountObservationError):reader()

    def test_drift_between_passes_rejected(self):
        calls=[]
        def collect(*args,**kwargs):
            value=fingerprint_files(*args,**kwargs);calls.append(True)
            if len(calls)==1:self.options.write_text('{"changed":true}')
            return value
        with patch('cloud_account_state_reader.fingerprint_files',side_effect=collect):
            with self.assertRaises(AccountObservationError):self.reader()
        self.assertEqual(len(calls),2)

    def test_cycle_evidence_changes_independently_from_preserved_configuration(self):
        first=self.reader()
        self.assertEqual(first['maintenance_cycle_digest'],self.reader()['maintenance_cycle_digest'])
        self.gate.release_after_review('initial_setup','a'*64)
        self.gate.drain('replacement_cycle');self.gate.hold('replacement_cycle')
        second=self.reader()
        self.assertNotEqual(first['maintenance_cycle_digest'],second['maintenance_cycle_digest'])
        self.assertEqual(first['protected_state_digest'],second['protected_state_digest'])
        self.assertEqual(first['maintenance'],second['maintenance'])
        self.assertNotIn('replacement_cycle',json.dumps(second))

    def test_new_hold_cycle_between_file_passes_is_not_mistaken_for_same_hold(self):
        calls=[]
        def collect(*args,**kwargs):
            value=fingerprint_files(*args,**kwargs);calls.append(True)
            if len(calls)==1:
                self.gate.release_after_review('initial_setup','a'*64)
                self.gate.drain('different_cycle');self.gate.hold('different_cycle')
            return value
        with patch('cloud_account_state_reader.fingerprint_files',side_effect=collect):
            with self.assertRaises(AccountObservationError):self.reader()
        self.assertEqual(len(calls),2)

    def test_deadline_and_lock_contention_fail_without_empty_success(self):
        clock=iter([0,2])
        with self.assertRaises(AccountObservationError):self.make_reader(monotonic=lambda:next(clock))()
        entered,release=threading.Event(),threading.Event()
        def hold():
            with self.gate.lock:entered.set();release.wait(4)
        thread=threading.Thread(target=hold);thread.start();self.assertTrue(entered.wait(1))
        try:
            started=time.monotonic()
            with self.assertRaises(AccountObservationError):self.reader()
            self.assertLess(time.monotonic()-started,2)
        finally:release.set();thread.join()

    def test_actual_gate_counters_preserved_and_not_released(self):
        self.gate.release_after_review('initial_setup','d'*64)
        self.gate.admit('fixture_work','original_call')
        self.assertEqual(self.reader()['maintenance'],dict(phase='open',active=1,supervision_active=0,unknown=0,completed=0))
        self.gate.finish('fixture_work',unknown=True)
        self.assertEqual(self.reader()['maintenance']['unknown'],1)
        self.assertEqual(self.gate.status()['unknown'],1)


if __name__=='__main__':unittest.main()
