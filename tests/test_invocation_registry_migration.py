import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'candidates'))
from invocation_registry import migrate_registry,load_registry
from cloud_maintenance_gate import MaintenanceError


class RegistryMigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='reg-',dir='/tmp');self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.source=self.root/'legacy.json'
        self.raw=b'{"AUTO_ABC": "1@s.whatsapp.net", "EXISTING": "2-3@g.us"}\n'
        self.source.write_bytes(self.raw);self.source.chmod(0o600)
        self.digest=hashlib.sha256(self.raw).hexdigest()
        self.destination=self.root/'new'

    def migrate(self,account='person-a',digest=None):
        return migrate_registry(self.source,self.destination,account,digest or self.digest,os.getuid(),os.getgid())

    def test_preserves_exact_bytes_and_aliases_then_allows_publisher_updates_both_accounts(self):
        for account,folder in (('person-a','whatsapp_mcp_refael'),('person-b','whatsapp_mcp_ortal')):
            self.destination=self.root/account
            path=self.migrate(account)
            self.assertEqual(path.read_bytes(),self.raw);self.assertEqual(self.source.read_bytes(),self.raw)
            self.assertEqual(path.stat().st_mode&0o777,0o600)
            self.assertEqual(path.parent.stat().st_mode&0o777,0o700)
            self.assertEqual(load_registry(self.destination,account),path)
            spec=importlib.util.spec_from_file_location('migrate_'+account,ROOT/folder/'slack_signal.py')
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            registry=module.WatchRegistry({},path)
            self.assertEqual(registry.register('1@s.whatsapp.net'),'AUTO_ABC')
            new_alias=registry.register('4@s.whatsapp.net')
            self.assertTrue(new_alias.startswith('AUTO_'))
            self.assertEqual(load_registry(self.destination,account),path)
            self.assertEqual(module.WatchRegistry({},path).register('4@s.whatsapp.net'),new_alias)
            self.assertEqual(self.source.read_bytes(),self.raw)
            with self.assertRaises(MaintenanceError):load_registry(self.destination,'foreign-account')

    def test_wrong_digest_existing_destination_and_incomplete_destination_are_not_overwritten(self):
        with self.assertRaises(MaintenanceError):self.migrate(digest='0'*64)
        self.assertFalse(self.destination.exists())
        path=self.migrate();original=path.read_bytes()
        with self.assertRaises(MaintenanceError):self.migrate()
        self.assertEqual(path.read_bytes(),original)
        self.destination=self.root/'partial';self.destination.mkdir(mode=0o700)
        with self.assertRaises(MaintenanceError):self.migrate()
        self.assertEqual(list(self.destination.iterdir()),[])
        with self.assertRaises(MaintenanceError):load_registry(self.destination,'person-a')

    def test_source_change_during_copy_retains_source_and_incomplete_target_for_review(self):
        import invocation_registry
        write=invocation_registry._write
        def changing_write(path,*args):
            write(path,*args)
            if path.name=='slack-watch-chats.json':self.source.write_bytes(b'{}')
        with patch('invocation_registry._write',side_effect=changing_write):
            with self.assertRaises(MaintenanceError):self.migrate()
        self.assertEqual(self.source.read_bytes(),b'{}')
        self.assertEqual((self.destination/'slack-watch-chats.json').read_bytes(),self.raw)
        self.assertFalse((self.destination/'migration.json').exists())
        with self.assertRaises(MaintenanceError):load_registry(self.destination,'person-a')

    def test_missing_source_requires_explicit_empty_digest(self):
        self.source.unlink()
        with self.assertRaises(MaintenanceError):self.migrate()
        self.assertFalse(self.destination.exists())
        path=self.migrate(digest=hashlib.sha256(b'{}').hexdigest())
        self.assertEqual(path.read_bytes(),b'{}');self.assertFalse(self.source.exists())
        self.assertTrue(json.loads((self.destination/'migration.json').read_text())['source_missing'])

    def test_invalid_duplicate_or_nonprivate_source_is_rejected_before_destination(self):
        invalid=[b'{"AUTO_A":"1@s.whatsapp.net","AUTO_A":"2@s.whatsapp.net"}',
                 b'{"AUTO_A":"1@s.whatsapp.net","AUTO_B":"1@s.whatsapp.net"}',
                 b'{"bad alias":"1@s.whatsapp.net"}',b'{"AUTO_A":"not-a-chat"}',b'[]']
        for raw in invalid:
            self.source.write_bytes(raw)
            with self.assertRaises(MaintenanceError):self.migrate(digest=hashlib.sha256(raw).hexdigest())
            self.assertFalse(self.destination.exists())
        self.source.write_bytes(self.raw);self.source.chmod(0o644)
        with self.assertRaises(MaintenanceError):self.migrate()
        self.source.chmod(0o600)
        other=self.root/'other';self.source.rename(other);self.source.symlink_to(other)
        with self.assertRaises(MaintenanceError):self.migrate()
        self.source.unlink();os.link(other,self.source)
        with self.assertRaises(MaintenanceError):self.migrate()
        self.assertFalse(self.destination.exists())

    def test_fsync_failure_does_not_mark_incomplete_registry_ready(self):
        import invocation_registry
        sync=invocation_registry._sync
        def fail(path):
            if Path(path)==self.destination:raise OSError('synthetic sync failure')
            sync(path)
        with patch('invocation_registry._sync',side_effect=fail):
            with self.assertRaises(MaintenanceError):self.migrate()
        self.assertEqual(self.source.read_bytes(),self.raw)
        self.assertFalse((self.destination/'migration.json').exists())
        with self.assertRaises(MaintenanceError):load_registry(self.destination,'person-a')


if __name__=='__main__':unittest.main()
