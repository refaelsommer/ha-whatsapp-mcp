import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_recovery_manifest import collect_recovery_files,RecoveryManifestError
from cloud_maintenance_gate import MaintenanceGate


class RecoveryManifestTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.data=self.root/'data';self.data.mkdir(mode=0o700)
        self.file=self.data/'state.sqlite';self.file.write_bytes(b'private synthetic state');self.file.chmod(0o600)
        self.gate=MaintenanceGate(self.root/'gate','person-a',initialize=True);self.addCleanup(self.gate.close)
        self.cycle=self.gate.status()['maintenance_id']
        self.inventory={'state.sqlite':dict(owner=os.getuid(),optional=False),
                        'state.sqlite-wal':dict(owner=os.getuid(),optional=True)}

    def collect(self,**kwargs):
        return collect_recovery_files(self.data,'person-a',self.inventory,self.gate,self.cycle,
                                      root_owner=os.getuid(),**kwargs)

    def test_streamed_content_and_explicit_absence_without_new_files(self):
        before=set(self.data.iterdir());result=self.collect()
        self.assertEqual(result['required_files'],{'data/state.sqlite':dict(size=23,
            sha256=hashlib.sha256(b'private synthetic state').hexdigest()),'data/state.sqlite-wal':{'absent':True}})
        self.assertEqual(set(self.data.iterdir()),before)
        self.assertFalse(result['inventory_complete']);self.assertFalse(result['recovery_verified'])
        self.assertFalse(result['execution_authorized']);self.assertTrue(result['stable_across_reads'])

    def test_missing_required_symlinks_hardlinks_modes_and_budget_deny(self):
        with self.assertRaises(RecoveryManifestError):self.collect(max_bytes=1)
        self.file.chmod(0o644)
        with self.assertRaises(RecoveryManifestError):self.collect()
        self.file.chmod(0o600);os.link(self.file,self.data/'link')
        with self.assertRaises(RecoveryManifestError):self.collect()
        (self.data/'link').unlink();self.file.unlink()
        with self.assertRaises(RecoveryManifestError):self.collect()
        self.file.symlink_to(self.root/'outside')
        with self.assertRaises(RecoveryManifestError):self.collect()

    def test_public_file_mode_requires_explicit_inventory_declaration(self):
        self.file.chmod(0o644)
        with self.assertRaises(RecoveryManifestError):self.collect()
        self.inventory['state.sqlite']['public']=True
        self.assertEqual(self.collect()['required_files']['data/state.sqlite']['size'],23)
        self.file.chmod(0o666)
        with self.assertRaises(RecoveryManifestError):self.collect()

    def test_source_file_permissions_match_archive_requirements_without_repair(self):
        from cloud_backup_archive import _required_permissions
        for public in (False,True):
            self.inventory['state.sqlite']['public']=public
            for mode in (0o400,0o600,0o644,0o000,0o200,0o700,0o660,0o4600,0o2600,0o1600):
                with self.subTest(public=public,mode=oct(mode)):
                    self.file.chmod(mode)
                    key='data/tls-cert.pem' if public else 'data/state.sqlite'
                    try:_required_permissions(key,mode)
                    except ValueError:
                        with self.assertRaises(RecoveryManifestError):self.collect()
                    else:self.collect()
                    self.assertEqual(self.file.stat().st_mode&0o7777,mode)
        self.file.chmod(0o600)

    def test_unsafe_parent_modes_reject_before_content_and_are_not_repaired(self):
        parent=self.data/'nested';parent.mkdir(mode=0o700)
        self.file.rename(parent/'state');self.inventory={'nested/state':dict(owner=os.getuid(),optional=False)}
        try:
            for mode in (0o1700,0o2700,0o4700,0o777,0o300,0o600):
                parent.chmod(mode)
                for coverage in (None,{}):
                    with self.subTest(mode=oct(mode),coverage=coverage), patch('cloud_recovery_manifest.os.read') as read:
                        with self.assertRaises(RecoveryManifestError):self.collect(socket_inventory=coverage)
                        read.assert_not_called()
                self.assertEqual(parent.stat().st_mode&0o7777,mode)
        finally:parent.chmod(0o700)

    def test_invalid_paths_or_cross_account_status_rejected_before_read(self):
        for name in ('../outside','/outside','dir//file','./state','a\\b'):
            self.inventory={name:dict(owner=os.getuid(),optional=False)}
            with self.assertRaises(RecoveryManifestError):self.collect()
        with self.assertRaises(RecoveryManifestError):
            collect_recovery_files(self.data,'person-b',{},self.gate,self.cycle,root_owner=os.getuid())

    def test_changed_cycle_and_content_during_read_are_rejected(self):
        original=os.read;seen=[False]
        def mutate(fd,size):
            value=original(fd,size)
            if value and not seen[0]:
                seen[0]=True;self.file.write_bytes(b'changed state')
            return value
        with patch('cloud_recovery_manifest.os.read',side_effect=mutate):
            with self.assertRaises(RecoveryManifestError):self.collect()
        self.cycle='wrong_cycle'
        with self.assertRaises(RecoveryManifestError):self.collect()

    def test_active_supervision_and_replaced_parent_directory_denied(self):
        ticket=self.gate.begin_supervision('fixture_supervision')
        with self.assertRaises(RecoveryManifestError):self.collect()
        # Use a fresh gate rather than release an uncertain supervision outcome.
        self.gate.close()
        self.gate=MaintenanceGate(self.root/'other-gate','person-a',initialize=True)
        self.addCleanup(self.gate.close);self.cycle=self.gate.status()['maintenance_id']
        parent=self.data/'nested';parent.mkdir(mode=0o700)
        self.file.rename(parent/'state');self.inventory={'nested/state':dict(owner=os.getuid(),optional=False)}
        original=os.read;changed=[False]
        def replace(fd,size):
            value=original(fd,size)
            if value and not changed[0]:
                changed[0]=True;parent.rename(self.data/'old')
                parent.mkdir(mode=0o700);(parent/'state').write_bytes(value);(parent/'state').chmod(0o600)
            return value
        with patch('cloud_recovery_manifest.os.read',side_effect=replace):
            with self.assertRaises(RecoveryManifestError):self.collect()

    @unittest.skipUnless(os.getuid()==0, 'requires actual root/service ownership')
    def test_root_lock_in_service_directory_requires_explicit_parent_owner(self):
        parent=self.data/'cloud-media';parent.mkdir(mode=0o700);os.chown(parent,65532,65532)
        lock=parent/'supervisor.lock';lock.write_bytes(b'');lock.chmod(0o600)
        self.inventory={'cloud-media/supervisor.lock':dict(owner=0,optional=False)}
        with self.assertRaises(RecoveryManifestError):self.collect()
        self.inventory['cloud-media/supervisor.lock']['parent_owner']=65532
        self.assertEqual(self.collect()['required_files']['data/cloud-media/supervisor.lock'],
                         dict(size=0,sha256=hashlib.sha256(b'').hexdigest()))
        os.chown(lock,65532,65532)
        with self.assertRaises(RecoveryManifestError):self.collect()
        os.chown(lock,0,0);os.chown(parent,65531,65531)
        with self.assertRaises(RecoveryManifestError):self.collect()
        os.chown(parent,65532,65532);parent.chmod(0o777)
        with self.assertRaises(RecoveryManifestError):self.collect()

    def test_declared_file_group_is_enforced_without_changing_file(self):
        self.inventory['state.sqlite']['group']=os.getgid()
        self.assertEqual(self.collect()['required_files']['data/state.sqlite']['size'],23)
        for value in (os.getgid()+1,True,-1,'0',None):
            self.inventory['state.sqlite']['group']=value
            with self.assertRaises(RecoveryManifestError):self.collect()
        self.assertEqual(self.file.stat().st_gid,os.getgid())

    def test_invalid_explicit_parent_owner_is_rejected(self):
        for value in (True,-1,'0',None):
            self.inventory['state.sqlite']['parent_owner']=value
            with self.assertRaises(RecoveryManifestError):self.collect()

    def test_stable_directory_metadata_includes_empty_directories_and_root(self):
        empty=self.data/'empty';empty.mkdir(mode=0o700);empty.chmod(0o750)
        result=self.collect(socket_inventory={})
        self.assertEqual(result['required_directories'],{
            'data':dict(uid=os.getuid(),gid=os.getgid(),mode=0o700),
            'data/empty':dict(uid=os.getuid(),gid=os.getgid(),mode=0o750)})
        self.assertIsNone(self.collect()['required_directories'])

    def test_directory_only_change_during_file_read_rejects_snapshot(self):
        empty=self.data/'empty';empty.mkdir(mode=0o700)
        original=os.read;changed=[False]
        def mutate(fd,size):
            result=original(fd,size)
            if result and not changed[0]:changed[0]=True;empty.chmod(0o750)
            return result
        with patch('cloud_recovery_manifest.os.read',side_effect=mutate):
            with self.assertRaises(RecoveryManifestError):self.collect(socket_inventory={})
        self.assertEqual(self.file.read_bytes(),b'private synthetic state')

    def test_closed_roster_rejects_extra_regular_files_without_reading_them(self):
        self.assertFalse(self.collect()['regular_file_coverage_verified'])
        self.assertTrue(self.collect(socket_inventory={})['regular_file_coverage_verified'])
        extra=self.data/'nested';extra.mkdir(mode=0o700)
        unexpected=extra/'payload';unexpected.write_bytes(b'not approved');unexpected.chmod(0o600)
        self.assertFalse(self.collect()['regular_file_coverage_verified'])
        with patch('cloud_recovery_manifest.os.read',side_effect=AssertionError('No file reads expected')):
            with self.assertRaises(RecoveryManifestError):self.collect(socket_inventory={})
        self.assertEqual(unexpected.read_bytes(),b'not approved')

    def test_closed_roster_checks_exact_socket_type_owner_and_mode(self):
        import socket
        endpoint=self.data/'fixture.sock'
        server=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);self.addCleanup(server.close)
        server.bind(str(endpoint));endpoint.chmod(0o600)
        allowed={'fixture.sock':dict(owner=os.getuid(),group=os.getgid())}
        with self.assertRaises(RecoveryManifestError):self.collect(socket_inventory={})
        self.assertTrue(self.collect(socket_inventory=allowed)['regular_file_coverage_verified'])
        for item in (dict(owner=os.getuid()+1,group=os.getgid()),dict(owner=os.getuid(),group=os.getgid()+1)):
            with self.assertRaises(RecoveryManifestError):self.collect(socket_inventory={'fixture.sock':item})
        endpoint.chmod(0o666)
        with self.assertRaises(RecoveryManifestError):self.collect(socket_inventory=allowed)
        endpoint.unlink();endpoint.write_bytes(b'');endpoint.chmod(0o600)
        with self.assertRaises(RecoveryManifestError):self.collect(socket_inventory=allowed)

    def test_closed_roster_rejects_links_fifos_and_new_entries_during_hashing(self):
        extra=self.data/'extra'
        extra.symlink_to(self.file)
        with self.assertRaises(RecoveryManifestError):self.collect(socket_inventory={})
        extra.unlink();os.mkfifo(extra,0o600)
        with self.assertRaises(RecoveryManifestError):self.collect(socket_inventory={})
        extra.unlink();original=os.read;changed=[False]
        def add(fd,size):
            value=original(fd,size)
            if value and not changed[0]:
                changed[0]=True;extra.write_bytes(b'new');extra.chmod(0o600)
            return value
        with patch('cloud_recovery_manifest.os.read',side_effect=add):
            with self.assertRaises(RecoveryManifestError):self.collect(socket_inventory={})

    def test_closed_roster_depth_bound_and_unsafe_directory(self):
        nested=self.data/'nested';nested.mkdir(mode=0o700)
        nested.chmod(0o777)
        with self.assertRaises(RecoveryManifestError):self.collect(socket_inventory={})
        nested.chmod(0o700)
        for _ in range(16):nested=nested/'n';nested.mkdir(mode=0o700)
        with self.assertRaises(RecoveryManifestError):self.collect(socket_inventory={})

    def test_clock_regression_and_expired_budget_rejected(self):
        for next_value in (-1,301):
            times=iter([0,next_value])
            with self.assertRaises(RecoveryManifestError):self.collect(monotonic=lambda:next(times))


if __name__=='__main__':unittest.main()
