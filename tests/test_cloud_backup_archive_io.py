import io
from pathlib import Path
import sys
import tarfile
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_backup_archive import _CheckedReader


class BackupReaderTests(unittest.TestCase):
    def test_tar_member_can_rewind_after_header_probe(self):
        source=io.BytesIO()
        with tarfile.open(fileobj=source,mode='w') as archive:
            member=tarfile.TarInfo('component.tar');member.size=64
            archive.addfile(member,io.BytesIO(b'h'*32+b'p'*32))
        source.seek(0)
        checked=_CheckedReader(source,lambda:None)
        with tarfile.open(fileobj=checked,mode='r:') as archive:
            with archive.extractfile('component.tar') as member:
                wrapped=_CheckedReader(member,lambda:None)
                self.assertEqual(wrapped.read(32),b'h'*32)
                self.assertTrue(wrapped.seekable())
                wrapped.seek(0)
                self.assertEqual(wrapped.read(64),b'h'*32+b'p'*32)
        with self.assertRaises(ValueError):checked.read(2*1024*1024+1)
