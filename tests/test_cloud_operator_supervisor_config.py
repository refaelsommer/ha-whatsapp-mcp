import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_operator_supervisor_config import initialize_operator_supervisor,load_operator_supervisor
from supervisor_transport import SupervisorTransportError


@unittest.skipUnless(os.geteuid()==0,'Native root fixture required')
class OperatorSupervisorConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.root.chmod(0o700);self.directory=self.root/'supervisor'
        self.slugs=dict(zip(('person-a','person-b','gateway'),('fixture_a','fixture_b','fixture_gateway')))
        self.bindings={r:dict(slug=s) for r,s in self.slugs.items()}
        self.token='fixture-token-'+'x'*32

    def initialize(self):
        return initialize_operator_supervisor(self.directory,token=self.token,slugs=self.slugs)

    def test_offline_private_provisioning_and_scoped_loading(self):
        with patch('supervisor_transport.http.client.HTTPConnection',side_effect=AssertionError('configuration must stay offline')):
            self.assertIsNone(self.initialize())
            transport=load_operator_supervisor(self.directory,self.bindings)
        self.assertEqual(self.directory.stat().st_mode&0o777,0o700)
        self.assertEqual((self.directory/'supervisor.json').stat().st_mode&0o777,0o600)
        self.assertNotIn(self.token,repr(transport))
        for slug in self.slugs.values():
            self.assertTrue(transport._allowed('GET','/addons/'+slug+'/info',None))
            self.assertTrue(transport._allowed('POST','/store/addons/'+slug+'/update',{'background':True,'backup':False}))
        self.assertFalse(transport._allowed('POST','/store/addons/foreign/update',{'background':True,'backup':False}))

    def test_wrong_role_mapping_and_unsafe_files_are_rejected_without_overwrite(self):
        self.initialize();path=self.directory/'supervisor.json';original=path.read_bytes()
        with self.assertRaises(SupervisorTransportError):self.initialize()
        self.assertEqual(path.read_bytes(),original)
        wrong=dict(self.bindings,**{'person-a':self.bindings['person-b'],'person-b':self.bindings['person-a']})
        with self.assertRaises(SupervisorTransportError):load_operator_supervisor(self.directory,wrong)
        path.chmod(0o644)
        with self.assertRaises(SupervisorTransportError):load_operator_supervisor(self.directory,self.bindings)
        path.chmod(0o600);saved=path.with_name('saved.json');path.rename(saved);path.symlink_to(saved)
        with self.assertRaises(SupervisorTransportError):load_operator_supervisor(self.directory,self.bindings)
        path.unlink();os.link(saved,path)
        with self.assertRaises(SupervisorTransportError):load_operator_supervisor(self.directory,self.bindings)

    def test_partial_and_changed_configuration_deny_loading(self):
        self.directory.mkdir(mode=0o700)
        with self.assertRaises(SupervisorTransportError):self.initialize()
        with self.assertRaises(SupervisorTransportError):load_operator_supervisor(self.directory,self.bindings)
        self.directory.rmdir();self.initialize()
        from cloud_operator_supervisor_config import _config
        def changed(raw):
            result=_config(raw);path=self.directory/'supervisor.json'
            value=json.loads(path.read_bytes());value['token']='changed-fixture-'+'y'*32;path.write_text(json.dumps(value))
            return result
        with patch('cloud_operator_supervisor_config._config',side_effect=changed):
            with self.assertRaises(SupervisorTransportError):load_operator_supervisor(self.directory,self.bindings)
