import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_observation_clients import initialize_client_bindings,open_preservation_collector,initialize_clients_from_services
from cloud_account_observation import AccountObservationError
from cloud_artifact_check import COMPONENTS
from cloud_observation_transport import ObservationTransport


class ClientBoundaryTests(unittest.TestCase):
    def test_nonroot_has_no_files_or_provider_calls(self):
        request=Mock()
        with tempfile.TemporaryDirectory() as temp,patch('cloud_observation_clients.os.geteuid',return_value=65532):
            with self.assertRaises(AccountObservationError):initialize_client_bindings(Path(temp)/'private',{})
            with self.assertRaises(AccountObservationError):initialize_clients_from_services(Path(temp)/'private',{}, {})
            with self.assertRaises(AccountObservationError):open_preservation_collector(temp,request,{}, {})
            self.assertEqual(list(Path(temp).iterdir()),[]);request.assert_not_called()


@unittest.skipUnless(os.geteuid()==0 and os.environ.get('WA_TEST_TLS_DIRECTORY'),'Native root TLS fixture required')
class PrivateClientTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.root.chmod(0o700);self.directory=self.root/'clients'
        ca=(Path(os.environ['WA_TEST_TLS_DIRECTORY'])/'cert.pem').read_text()
        self.bindings={role:dict(url=f'https://127.0.0.1:{9000+i}'+ObservationTransport.PATH,
            ca_pem=ca,token=chr(97+i)*32) for i,role in enumerate(COMPONENTS)}
        self.profiles={role:chr(97+i)*64 for i,role in enumerate(COMPONENTS)}
        self.host={role:dict(slug='fixture_'+role.replace('-','_'),repository='fixture_repo') for role in COMPONENTS}
        self.request=Mock()

    def open(self):return open_preservation_collector(self.directory,self.request,self.host,self.profiles)

    def test_private_setup_and_construction_make_no_network_calls(self):
        before=copy.deepcopy(self.bindings)
        with patch('socket.create_connection') as connect:
            self.assertIsNone(initialize_client_bindings(self.directory,self.bindings))
            collector=self.open()
            self.assertTrue(callable(collector));self.request.assert_not_called();connect.assert_not_called()
        self.assertTrue(before==self.bindings)
        for path in self.directory.iterdir():self.assertEqual(path.stat().st_mode&0o777,0o600)
        self.assertEqual(self.directory.stat().st_mode&0o777,0o700)
        self.assertEqual(len((self.directory/'preservation.key').read_bytes()),32)

    def test_reinitialization_and_partial_state_never_overwrite(self):
        initialize_client_bindings(self.directory,self.bindings)
        def fingerprints():return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.directory.iterdir()}
        before=fingerprints()
        with self.assertRaises(AccountObservationError):initialize_client_bindings(self.directory,self.bindings)
        self.assertEqual(fingerprints(),before)
        (self.directory/'clients.json').unlink();before=fingerprints()
        with self.assertRaises(AccountObservationError):initialize_client_bindings(self.directory,self.bindings)
        self.assertEqual(fingerprints(),before)
        with self.assertRaises(AccountObservationError):self.open()

    def test_foreign_ambiguous_and_nonprivate_destinations_denied_before_claim(self):
        for mode in ('missing','duplicate_endpoint','duplicate_token','public','zero_port','bad_ca','profile_in_file'):
            value=copy.deepcopy(self.bindings)
            if mode=='missing':value.pop('gateway')
            if mode=='duplicate_endpoint':value['person-b']['url']=value['person-a']['url']
            if mode=='duplicate_token':value['person-b']['token']=value['person-a']['token']
            if mode=='public':value['person-a']['url']='https://8.8.8.8:443'+ObservationTransport.PATH
            if mode=='zero_port':value['person-a']['url']='https://127.0.0.1:0'+ObservationTransport.PATH
            if mode=='bad_ca':value['person-a']['ca_pem']='PRIVATE_BAD_CA'
            if mode=='profile_in_file':value['person-a']['profile_digest']='a'*64
            with self.subTest(mode=mode),self.assertRaises(AccountObservationError) as error:
                initialize_client_bindings(self.directory,value)
            self.assertNotIn('PRIVATE',str(error.exception));self.assertFalse(self.directory.exists())

    def test_profile_owner_permission_and_link_checks_fail_before_provider_use(self):
        initialize_client_bindings(self.directory,self.bindings)
        original=self.profiles;self.profiles={}
        with self.assertRaises(AccountObservationError):self.open()
        self.profiles=original
        path=self.directory/'clients.json'
        os.chown(path,65532,65532)
        with self.assertRaises(AccountObservationError):self.open()
        os.chown(path,0,0);path.chmod(0o644)
        with self.assertRaises(AccountObservationError):self.open()
        path.chmod(0o600);os.link(path,self.directory/'linked.json')
        with self.assertRaises(AccountObservationError):self.open()
        (self.directory/'linked.json').unlink()
        saved=self.directory/'saved.json';path.rename(saved);path.symlink_to(saved)
        with self.assertRaises(AccountObservationError):self.open()
        self.request.assert_not_called()


    def services(self):
        roots={};urls={}
        for index,role in enumerate(COMPONENTS):
            root=self.root/role;root.mkdir(mode=0o700)
            source=root/'cloud-observation';source.mkdir(mode=0o700)
            config=dict(version=1,account=role,bind_host='127.0.0.1',bind_port=9000+index,
                        token=self.bindings[role]['token'])
            for name,value in {'service.json':json.dumps(config),'tls-cert.pem':self.bindings[role]['ca_pem']}.items():
                path=source/name;path.write_text(value);path.chmod(0o600)
            roots[role]=root;urls[role]=self.bindings[role]['url']
        return roots,urls

    def test_service_transfer_copies_only_connection_fields_without_network(self):
        roots,urls=self.services()
        with patch('socket.create_connection') as connect:
            self.assertIsNone(initialize_clients_from_services(self.directory,roots,urls))
            self.assertTrue(callable(self.open()));connect.assert_not_called()
        value=json.loads((self.directory/'clients.json').read_text())
        self.assertEqual(value,dict(version=1,accounts=self.bindings))
        self.assertEqual(set(p.name for p in self.directory.iterdir()),{'clients.json','preservation.key'})
        before=(self.directory/'clients.json').read_bytes()
        with self.assertRaises(AccountObservationError):initialize_clients_from_services(self.directory,roots,urls)
        self.assertEqual((self.directory/'clients.json').read_bytes(),before)

    def test_service_transfer_rejects_foreign_account_endpoint_and_unsafe_source(self):
        roots,urls=self.services();path=roots['person-b']/'cloud-observation/service.json'
        original=path.read_text()
        for mode in ('foreign','endpoint','extra','public_mode','symlink'):
            with self.subTest(mode=mode):
                config=json.loads(original)
                if mode=='foreign':config['account']='person-a'
                if mode=='endpoint':config['bind_port']=9999
                if mode=='extra':config['private_field']='PRIVATE_SOURCE'
                path.write_text(json.dumps(config))
                if mode=='public_mode':path.chmod(0o644)
                if mode=='symlink':
                    path.rename(path.with_name('saved.json'));path.symlink_to('saved.json')
                with self.assertRaises(AccountObservationError) as error:
                    initialize_clients_from_services(self.directory,roots,urls)
                self.assertNotIn('PRIVATE_SOURCE',str(error.exception))
                self.assertFalse(self.directory.exists())
                if mode=='symlink':path.unlink();path.with_name('saved.json').rename(path)
                path.chmod(0o600);path.write_text(original)

    def test_service_transfer_rechecks_sources_before_destination_creation(self):
        roots,urls=self.services()
        from cloud_observation_clients import _private_file
        target=roots['person-a']/'cloud-observation/service.json'
        calls=0
        def changed(path):
            nonlocal calls
            value=_private_file(path)
            if path==target:
                calls+=1
                if calls==2:return (value[0]+b' ',value[1])
            return value
        with patch('cloud_observation_clients._private_file',side_effect=changed):
            with self.assertRaises(AccountObservationError):initialize_clients_from_services(self.directory,roots,urls)
        self.assertFalse(self.directory.exists())


if __name__=='__main__':unittest.main()
