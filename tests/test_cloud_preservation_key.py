from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_preservation_key import initialize_key, load_key, PreservationKeyError, NAME
from cloud_configuration_digest import configuration_digest


class PreservationKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.directory=Path(self.tmp.name);self.directory.chmod(0o700)

    def test_initialize_and_restart_keep_key_and_digest(self):
        key=initialize_key(self.directory)
        self.assertEqual(len(key),32)
        self.assertEqual((self.directory/NAME).stat().st_mode & 0o777,0o600)
        raw=b'{"component":"person-a","slug":"fixture","repository":"repo","options":{"allowed":["fixture"]},"system_options":{"boot":true},"protected_state":{"tunnel":"fixture"}}'
        self.assertEqual(configuration_digest(raw,key),configuration_digest(raw,load_key(self.directory)))
        result=subprocess.run([sys.executable,'-c',
            'import sys;sys.path.insert(0,sys.argv[1]);from cloud_preservation_key import load_key;from hashlib import sha256;print(sha256(load_key(sys.argv[2])).hexdigest())',
            str(Path(__file__).parents[1]/'scripts'),str(self.directory)],capture_output=True,text=True,check=True)
        import hashlib
        self.assertEqual(result.stdout.strip(),hashlib.sha256(key).hexdigest())
        self.assertEqual(sorted(p.name for p in self.directory.iterdir()),[NAME,'preservation.lock'])

    def test_missing_corrupt_or_existing_keys_never_regenerated(self):
        with self.assertRaises(PreservationKeyError):load_key(self.directory)
        self.assertFalse((self.directory/NAME).exists())
        key=initialize_key(self.directory)
        with self.assertRaises(PreservationKeyError):initialize_key(self.directory)
        self.assertEqual(load_key(self.directory),key)
        (self.directory/NAME).write_bytes(b'corrupt')
        for method in [initialize_key,load_key]:
            with self.assertRaises(PreservationKeyError):method(self.directory)
        self.assertEqual((self.directory/NAME).read_bytes(),b'corrupt')

    def test_symlinks_hardlinks_and_broad_permissions_rejected(self):
        key=initialize_key(self.directory)
        path=self.directory/NAME
        path.chmod(0o644)
        with self.assertRaises(PreservationKeyError):load_key(self.directory)
        path.chmod(0o600)
        os.link(path,self.directory/'alias')
        with self.assertRaises(PreservationKeyError):load_key(self.directory)
        (self.directory/'alias').unlink()
        path.rename(self.directory/'original');path.symlink_to('original')
        with self.assertRaises(PreservationKeyError):load_key(self.directory)
        self.assertEqual((self.directory/'original').read_bytes(),key)
        self.directory.chmod(0o755)
        with self.assertRaises(PreservationKeyError):load_key(self.directory)

    def test_busy_storage_fails_without_wait_or_replacement(self):
        import fcntl
        key=initialize_key(self.directory)
        with (self.directory/'preservation.lock').open('rb') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
            for method in [initialize_key,load_key]:
                with self.assertRaises(PreservationKeyError):method(self.directory)
        self.assertEqual(load_key(self.directory),key)

    def test_failed_publication_leaves_no_key_or_temp_secret(self):
        with patch('cloud_preservation_key.os.link',side_effect=OSError('private fixture detail')):
            with self.assertRaises(PreservationKeyError) as caught:initialize_key(self.directory)
        self.assertNotIn('fixture',str(caught.exception))
        self.assertEqual([p.name for p in self.directory.iterdir()],['preservation.lock'])
        with self.assertRaises(PreservationKeyError):load_key(self.directory)

    def test_uncertain_directory_sync_preserves_published_key_without_retry(self):
        real=os.fsync
        calls=[]
        def fail_directory(fd):
            calls.append(fd)
            if len(calls)==2:raise OSError('fixture sync failure')
            return real(fd)
        with patch('cloud_preservation_key.os.fsync',side_effect=fail_directory):
            with self.assertRaises(PreservationKeyError):initialize_key(self.directory)
        key=load_key(self.directory)
        self.assertEqual(len(key),32)
        with self.assertRaises(PreservationKeyError):initialize_key(self.directory)
        self.assertEqual(load_key(self.directory),key)
