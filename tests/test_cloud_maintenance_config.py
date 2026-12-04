import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parents[1]/'scripts'))
from cloud_maintenance_config import load_participants
from cloud_maintenance_gate import MaintenanceGate, MaintenanceError
from cloud_maintenance_rpc import MaintenanceSocket


class MaintenanceConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='maint-conf-',dir='/tmp');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.value=dict(version=1,account='person-a',participants={'upload':'u'*32,'provider':'p'*32})
        self.path=self.root/'participants.json';self.write()

    def write(self,raw=None):
        self.path.write_bytes(raw if raw is not None else json.dumps(self.value).encode())
        self.path.chmod(0o600)

    def load(self):return load_participants(self.root,'person-a',('upload','provider'))

    def test_actual_protocol_both_accounts(self):
        for account in ('person-a','person-b'):
            with self.subTest(account=account):
                self.value['account']=account;self.write()
                gate=MaintenanceGate(self.root/account,account,initialize=True)
                gate.release_after_review('initial_setup','a'*64)
                server=MaintenanceSocket(self.root/'controller.sock',gate,{
                    role:{'token':token,'kinds':[role]} for role,token in self.value['participants'].items()})
                try:
                    server.start()
                    clients=load_participants(self.root,account,('upload','provider'))
                    for client in clients.values():client.admit('same_id','upload' if client is clients['upload'] else 'provider')
                    self.assertEqual(gate.status()['active'],2)
                    for client in clients.values():client.finish('same_id')
                    self.assertEqual(gate.status()['completed'],2)
                    self.assertNotIn('u'*32,repr(clients))
                finally:server.close();gate.close()

    def test_wrong_account_roles_and_versions(self):
        for change in ({'account':'person-b'},{'version':True},{'version':2},{'extra':1},
                       {'participants':{'upload':'u'*32}}, {'participants':{'upload':'u'*32,'provider':'u'*32}},
                       {'participants':{'upload':'short','provider':'p'*32}}):
            original=self.value.copy();self.value.update(change);self.write()
            with self.assertRaisesRegex(MaintenanceError,'^Maintenance configuration unavailable$'):self.load()
            self.value=original

    def test_malformed_and_duplicate_json(self):
        for raw in (b'',b'x'*8193,b'{"version":1,"version":1}',b'NaN',b'[]',b'\xff'):
            self.write(raw)
            with self.assertRaises(MaintenanceError):self.load()

    def test_private_modes(self):
        self.path.chmod(0o644)
        with self.assertRaises(MaintenanceError):self.load()
        self.path.chmod(0o600);self.root.chmod(0o755)
        with self.assertRaises(MaintenanceError):self.load()
        self.root.chmod(0o700)

    def test_symlink_hardlink_fifo_and_missing(self):
        target=self.root/'target';self.path.rename(target)
        self.path.symlink_to(target)
        with self.assertRaises(MaintenanceError):self.load()
        self.path.unlink();os.link(target,self.path)
        with self.assertRaises(MaintenanceError):self.load()
        self.path.unlink();os.mkfifo(self.path,0o600)
        with self.assertRaises(MaintenanceError):self.load()
        self.path.unlink()
        with self.assertRaises(MaintenanceError):self.load()

    def test_directory_symlink_and_invalid_trusted_bindings(self):
        link=self.root/'link';link.symlink_to(self.root,target_is_directory=True)
        for directory,roles in ((link,('upload','provider')),('relative',('upload',)),
                                (self.root,('upload','upload')),(self.root,('admin',)),(self.root,'upload')):
            with self.assertRaises(MaintenanceError):load_participants(directory,'person-a',roles)
