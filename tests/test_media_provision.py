from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
from media_controller import MediaGrant
from media_config import load_media_config
from media_ledger import TransferError
from media_provision import configure_media, recover_media_socket


class MediaProvisionTests(unittest.TestCase):
    def options(self,account):
        grant=MediaGrant(account,'fixture','31600000001@s.whatsapp.net','fixture.bin','application/octet-stream','',7,hashlib.sha256(b'fixture').hexdigest(),1000,1300)
        return dict(cloud_media_enabled=True,allow_send=True,cloud_media_config=json.dumps(dict(
            version=1,grant=asdict(grant),quota=1000,reserve=64*1024*1024)))

    def test_both_accounts_private_atomic_config_and_exclusive_owner(self):
        for account in ('person-a','person-b'):
            with self.subTest(account=account),tempfile.TemporaryDirectory() as directory:
                env={};root=Path(directory)
                owner=configure_media(self.options(account),root,account,True,os.getuid(),os.getgid(),env)
                self.assertIsNotNone(owner)
                try:
                    self.assertEqual(env['HA_DOT_MEDIA_ENABLED'],'true')
                    config=load_media_config(root/'cloud-media',account)
                    self.assertEqual(config.grant.account,account)
                    denied={}
                    self.assertIsNone(configure_media(self.options(account),root,account,True,os.getuid(),os.getgid(),denied))
                    self.assertEqual(denied['HA_DOT_MEDIA_ENABLED'],'false')
                    self.assertFalse(list((root/'cloud-media').glob('.media-config-*')))
                finally:owner.close()

    def test_disabled_invalid_and_no_cloud_never_activate(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for options,cloud in (({},True),(self.options('person-b'),True),(self.options('person-a'),False),
                                  (dict(self.options('person-a'),allow_send=False),True)):
                env={'HA_DOT_MEDIA_ENABLED':'true'}
                self.assertIsNone(configure_media(options,root,'person-a',cloud,os.getuid(),os.getgid(),env))
                self.assertEqual(env['HA_DOT_MEDIA_ENABLED'],'false')
            self.assertFalse((root/'cloud-media').exists())

    def test_only_dead_owned_socket_is_removed(self):
        with tempfile.TemporaryDirectory(prefix='mrecover-') as directory:
            path=Path(directory)/'rpc.sock'
            server=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
            server.bind(str(path));os.chmod(path,0o600);server.listen(1)
            try:
                with self.assertRaises(TransferError):recover_media_socket(path,os.getuid())
                self.assertTrue(path.is_socket())
            finally:server.close()
            recover_media_socket(path,os.getuid());self.assertFalse(path.exists())
            path.write_text('preserve')
            with self.assertRaises(TransferError):recover_media_socket(path,os.getuid())
            self.assertEqual(path.read_text(),'preserve')

    def test_symlink_directory_is_not_provisioned(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'elsewhere').mkdir();(root/'cloud-media').symlink_to(root/'elsewhere')
            self.assertIsNone(configure_media(self.options('person-a'),root,'person-a',True,os.getuid(),os.getgid(),{}))
            self.assertEqual(list((root/'elsewhere').iterdir()),[])
