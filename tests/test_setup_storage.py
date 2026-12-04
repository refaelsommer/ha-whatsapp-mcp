import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
from setup_storage import check_private_storage
from cloud_maintenance_gate import MaintenanceError


class SetupStorageTests(unittest.TestCase):
    def test_private_metadata_is_accepted_without_modifying_options(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'options.json';path.write_bytes(b'not parsed or read');path.chmod(0o600)
            before=path.stat()
            check_private_storage(root,owner=os.getuid())
            after=path.stat()
            self.assertEqual((before.st_mtime_ns,before.st_atime_ns),(after.st_mtime_ns,after.st_atime_ns))
            self.assertEqual(path.read_bytes(),b'not parsed or read')

    def test_exposed_directory_or_options_and_wrong_owner_fail_closed(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'options.json';path.touch();path.chmod(0o600)
            for directory_mode,file_mode in ((0o755,0o600),(0o710,0o600),(0o700,0o644),(0o700,0o640)):
                os.chmod(root,directory_mode);path.chmod(file_mode)
                with self.assertRaises(MaintenanceError):check_private_storage(root,owner=os.getuid())
                self.assertEqual(path.stat().st_mode&0o777,file_mode)
            os.chmod(root,0o700);path.chmod(0o600)
            with self.assertRaises(MaintenanceError):check_private_storage(root,owner=os.getuid()+1)

    def test_links_missing_options_and_non_regular_options_fail_closed(self):
        with tempfile.TemporaryDirectory() as root:
            base=Path(root);data=base/'data';data.mkdir(mode=0o700)
            with self.assertRaises(MaintenanceError):check_private_storage(data,owner=os.getuid())
            options=data/'options.json';options.mkdir()
            with self.assertRaises(MaintenanceError):check_private_storage(data,owner=os.getuid())
            options.rmdir();target=base/'private';target.touch(mode=0o600);options.symlink_to(target)
            with self.assertRaises(MaintenanceError):check_private_storage(data,owner=os.getuid())
            options.unlink();os.link(target,options)
            with self.assertRaises(MaintenanceError):check_private_storage(data,owner=os.getuid())
            options.unlink();options.touch(mode=0o600);link=base/'link';link.symlink_to(data)
            with self.assertRaises(MaintenanceError):check_private_storage(link,owner=os.getuid())
