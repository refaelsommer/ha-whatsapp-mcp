import copy
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
import cloud_operator_docker_config as config
from cloud_docker_inspection import DockerInspectionError
from cloud_observation_service import _private_directory, _private_file


class OperatorDockerConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.root.chmod(0o700)
        self.directory=self.root/'private'
        self.sock=socket.socket(socket.AF_UNIX);self.addCleanup(self.sock.close)
        self.path=self.root/'docker.sock';self.sock.bind(str(self.path));self.path.chmod(0o600)
        # Native CI is root. Local tests use the same privacy checks at current UID.
        self.addCleanup(patch.stopall)
        patch.object(config,'_private_directory',side_effect=lambda p:_private_directory(p,owner=os.geteuid())).start()
        patch.object(config,'_private_file',side_effect=lambda p:_private_file(p,owner=os.geteuid())).start()
        self.review=dict(version=1,mode='name',socket_path=str(self.path),owner_uid=os.geteuid(),api_version='v1.45',
            bindings={role:dict(container_name='/fixture_'+role,image_id='sha256:'+str(i)*64)
                      for i,role in enumerate(('person-a','person-b','gateway'),1)})

    def test_offline_roundtrip_is_private_and_account_bound(self):
        with patch('socket.socket.connect',side_effect=AssertionError('No startup connections')):
            config.initialize_operator_docker(self.directory,self.review)
            transport=config.load_operator_docker(self.directory,self.review)
        self.assertEqual(self.directory.stat().st_mode&0o777,0o700)
        self.assertEqual((self.directory/'docker.json').stat().st_mode&0o777,0o600)
        self.review['bindings']['person-a']['container_name']='/changed'
        self.assertEqual(transport._bindings['person-a']['container_name'],'/fixture_person-a')
        with self.assertRaises(DockerInspectionError):transport.inspect_container('foreign')

    def test_id_mode_and_explicit_mismatches(self):
        self.review['mode']='id'
        self.review['bindings']={role:dict(container_id=str(i)*64,image_id='sha256:'+str(i)*64)
                                for i,role in enumerate(self.review['bindings'],1)}
        config.initialize_operator_docker(self.directory,self.review)
        self.assertEqual(config.load_operator_docker(self.directory,self.review).CONTAINER_KEY,'container_id')
        for key,value in [('owner_uid',True),('version',True),('api_version','v1.44'),('mode','name')]:
            with self.subTest(key=key):
                changed=copy.deepcopy(self.review);changed[key]=value
                with self.assertRaises(DockerInspectionError):config.load_operator_docker(self.directory,changed)

    def test_swapped_account_bindings_and_changed_file_rejected(self):
        config.initialize_operator_docker(self.directory,self.review)
        changed=copy.deepcopy(self.review)
        changed['bindings']['person-a'],changed['bindings']['person-b']=changed['bindings']['person-b'],changed['bindings']['person-a']
        with self.assertRaises(DockerInspectionError):config.load_operator_docker(self.directory,changed)
        original=config._transport
        def mutate(value):
            result=original(value)
            (self.directory/'docker.json').write_text(json.dumps(changed))
            return result
        with patch.object(config,'_transport',side_effect=mutate):
            with self.assertRaises(DockerInspectionError):config.load_operator_docker(self.directory,self.review)

    def test_unsafe_files_and_reprovision_do_not_repair_or_overwrite(self):
        config.initialize_operator_docker(self.directory,self.review)
        path=self.directory/'docker.json';raw=path.read_bytes()
        with self.assertRaises(DockerInspectionError):config.initialize_operator_docker(self.directory,self.review)
        self.assertEqual(path.read_bytes(),raw)
        path.chmod(0o644)
        with self.assertRaises(DockerInspectionError):config.load_operator_docker(self.directory,self.review)
        self.assertEqual(path.stat().st_mode&0o777,0o644)
        path.chmod(0o600);saved=path.with_name('saved.json');path.rename(saved)
        path.symlink_to(saved)
        with self.assertRaises(DockerInspectionError):config.load_operator_docker(self.directory,self.review)
        path.unlink();os.link(saved,path)
        with self.assertRaises(DockerInspectionError):config.load_operator_docker(self.directory,self.review)

    def test_socket_replacement_denied_before_connection(self):
        config.initialize_operator_docker(self.directory,self.review)
        transport=config.load_operator_docker(self.directory,self.review)
        self.path.unlink();replacement=socket.socket(socket.AF_UNIX);self.addCleanup(replacement.close)
        replacement.bind(str(self.path));self.path.chmod(0o600)
        with patch('socket.socket.connect',side_effect=AssertionError('Must reject before connect')) as connect:
            with self.assertRaises(DockerInspectionError):transport.inspect_container('person-a')
            connect.assert_not_called()
