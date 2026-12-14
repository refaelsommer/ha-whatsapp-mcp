"""Black-box pre-ready checks. No model, media, connector or secrets."""
import hashlib
from pathlib import Path
import subprocess
import sys
from time import time
import unittest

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


if __name__ == '__main__':
    unittest.main()
