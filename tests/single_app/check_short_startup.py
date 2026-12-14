"""Black-box pre-ready checks. No model, media, connector or secrets."""
import hashlib
from pathlib import Path
import subprocess
import sys
from time import time
import unittest
import tempfile

BUILD = Path(__file__).resolve().parents[2] / 'scripts/dot-voice-build'
PIN = hashlib.sha256((BUILD / 'rehearse.py').read_bytes()).hexdigest()


class Startup(unittest.TestCase):
    def test_pre_ready(self):
        now = int(time())
        args = [str(BUILD), 'f'*64, str(BUILD), 'a'*64, PIN, str(now+250), 'auto', '1'*32]
        for index, replacement, code in [(None,None,20), (2,'relative',21), (4,'f'*64,22),
                (5,'unknown',24), (5,str(now+75),25), (5,str(now+600),26),
                (5,str(now*1000),24), (6,'invalid',27), (7,'0'*31,28),
                (7,'A'*32,28), (5,str(now+200),30)]:
            with self.subTest(code=code):
                test = args.copy()
                if index is None:
                    test.pop()
                else:
                    test[index] = replacement
                result = subprocess.run([sys.executable,'-I','-B',str(BUILD/'short.py'),*test],
                                          stdin=subprocess.DEVNULL, capture_output=True, timeout=5)
                self.assertEqual(result.returncode,code)
                self.assertEqual((result.stdout,result.stderr),(b'',b''))


@unittest.skipUnless(sys.platform == 'linux', 'Linux pre-interpreter checks')
class Launcher(unittest.TestCase):
    def test_only_verified_regular_executable_starts(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        def fixture(name, data=b'test'):
            path = root / name
            path.write_bytes(data)
            path.chmod(0o500)
            return hashlib.sha256(data).hexdigest()
        binary = root / 'python'
        py = fixture('python', b'#!/bin/sh\n[ "$#" -eq 11 ] && [ "$1" = -I ] && [ "$2" = -B ] || exit 90\nexit 0\n')
        cli = fixture('short.py')
        manifest = fixture('manifest.json')
        helper = fixture('rehearse.py')
        index = fixture('short-pins.json')
        args = [str(binary),py,cli,str(root),manifest,str(root),index,helper,'1','auto','0'*32]
        def run(expected):
            r = subprocess.run(['/bin/sh', str(BUILD/'launch-short.sh'), *args],
                               env={}, capture_output=True, timeout=5)
            self.assertEqual((r.returncode,r.stdout,r.stderr), (expected,b'',b''))
        run(0)
        for pos, code in [(1,42),(2,43),(7,44),(6,45),(4,46)]:
            original = args[pos]
            args[pos] = '0'*64
            run(code)
            args[pos] = original
        binary.rename(root/'other')
        binary.symlink_to(root/'other')
        run(41)
        binary.unlink()
        fixture('python',b'#!/bin/sh\nexit 91\n')
        run(42)


if __name__ == '__main__':
    unittest.main()
