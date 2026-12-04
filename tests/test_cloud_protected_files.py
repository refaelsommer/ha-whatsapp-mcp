import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_protected_files import fingerprint_files,ProtectedFilesError

KEY=b'x'*32


class ProtectedFilesTests(unittest.TestCase):
    def collect(self,root,inventory=None,account='person-a'):
        return fingerprint_files(root,account,inventory or {'token':{'path':'token','owner':os.getuid(),'optional':False}},KEY,root_owner=os.getuid())

    def test_present_absent_keyed_account_binding_without_secret_output(self):
        with tempfile.TemporaryDirectory() as root:
            token=Path(root)/'token';token.write_text('PRIVATE_TOKEN');token.chmod(0o600)
            first=self.collect(root);self.assertNotIn('PRIVATE',json.dumps(first))
            self.assertEqual(first,self.collect(root));self.assertNotEqual(first,self.collect(root,account='person-b'))
            token.chmod(0o400);self.assertNotEqual(first,self.collect(root));token.chmod(0o600)
            token.write_text('CHANGED');self.assertNotEqual(first,self.collect(root))
            missing={'optional':{'path':'missing/policy.json','owner':os.getuid(),'optional':True}}
            self.assertEqual(self.collect(root,missing),{'files':{'optional':{'state':'absent'}}})

    def test_links_public_modes_wrong_owner_and_fifo_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            token=Path(root)/'token';token.write_text('PRIVATE_TOKEN');token.chmod(0o644)
            with self.assertRaises(ProtectedFilesError):self.collect(root)
            token.chmod(0o600);os.link(token,Path(root)/'other')
            with self.assertRaises(ProtectedFilesError):self.collect(root)
            token.unlink();token.symlink_to('other')
            with self.assertRaises(ProtectedFilesError):self.collect(root)
            token.unlink();os.mkfifo(token,0o600)
            with self.assertRaises(ProtectedFilesError):self.collect(root)
            token.unlink();token.write_text('x');token.chmod(0o600)
            with self.assertRaises(ProtectedFilesError):self.collect(root,{'token':{'path':'token','owner':os.getuid()+1,'optional':False}})
            os.chmod(root,0o755)
            with self.assertRaises(ProtectedFilesError):self.collect(root)

    def test_nested_symlink_and_path_escape_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root)/'nested').symlink_to(root,target_is_directory=True)
            for name in ('../token','/token','nested/token','a/../token'):
                with self.assertRaises(ProtectedFilesError):self.collect(root,{'token':{'path':name,'owner':os.getuid(),'optional':True}})

    def test_missing_required_and_oversized_files_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ProtectedFilesError):self.collect(root)
            token=Path(root)/'token';token.write_bytes(b'x'*(1024*1024+1));token.chmod(0o600)
            with self.assertRaises(ProtectedFilesError):self.collect(root)

    def test_concurrent_replacement_is_not_accepted(self):
        with tempfile.TemporaryDirectory() as root:
            token=Path(root)/'token';token.write_bytes(b'original');token.chmod(0o600)
            real=os.read;changed=[False]
            def read(fd,size):
                data=real(fd,size)
                if not changed[0]:
                    changed[0]=True
                    replacement=Path(root)/'new';replacement.write_bytes(b'original');replacement.chmod(0o600)
                    replacement.replace(token)
                return data
            with patch('cloud_protected_files.os.read',side_effect=read):
                with self.assertRaises(ProtectedFilesError):self.collect(root)

    def test_nested_directory_replacement_is_detected(self):
        with tempfile.TemporaryDirectory() as root:
            nested=Path(root)/'nested';nested.mkdir(mode=0o700)
            token=nested/'token';token.write_bytes(b'original');token.chmod(0o600)
            real=os.read;changed=[False]
            def read(fd,size):
                data=real(fd,size)
                if not changed[0]:
                    changed[0]=True;nested.rename(Path(root)/'old')
                    nested.mkdir(mode=0o700);token.write_bytes(b'original');token.chmod(0o600)
                return data
            with patch('cloud_protected_files.os.read',side_effect=read):
                with self.assertRaises(ProtectedFilesError):
                    self.collect(root,{'token':{'path':'nested/token','owner':os.getuid(),'optional':False}})

    def test_explicit_public_certificate_and_traversable_directory_preserve_modes(self):
        with tempfile.TemporaryDirectory() as root:
            cert=Path(root)/'cert.pem';cert.write_text('PUBLIC_FIXTURE_CERT');cert.chmod(0o644);os.chmod(root,0o755)
            inventory={'certificate':{'path':'cert.pem','owner':os.getuid(),'optional':False,'public':True}}
            with self.assertRaises(ProtectedFilesError):self.collect(root,inventory)
            result=fingerprint_files(root,'person-a',inventory,KEY,root_owner=os.getuid(),traversable_directories=True)
            self.assertEqual(result['files']['certificate']['mode'],0o644)
            self.assertEqual(cert.stat().st_mode&0o777,0o644);self.assertEqual(Path(root).stat().st_mode&0o777,0o755)
            del inventory['certificate']['public']
            with self.assertRaises(ProtectedFilesError):
                fingerprint_files(root,'person-a',inventory,KEY,root_owner=os.getuid(),traversable_directories=True)
            inventory['certificate']['public']=True
            for directory_mode,file_mode in ((0o777,0o644),(0o755,0o666),(0o755,0o755)):
                os.chmod(root,directory_mode);cert.chmod(file_mode)
                with self.assertRaises(ProtectedFilesError):
                    fingerprint_files(root,'person-a',inventory,KEY,root_owner=os.getuid(),traversable_directories=True)
