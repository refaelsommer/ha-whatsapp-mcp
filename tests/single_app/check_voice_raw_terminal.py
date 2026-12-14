"""Non-echo PTY conformance. Synthetic bytes only."""
from hashlib import sha256
import json
import os
from pathlib import Path
from select import select
import sys
from threading import Thread
import tty
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'clients'), str(ROOT/'whatsapp_mcp')]
import dot_voice_pty as pty


class Terminal(unittest.TestCase):
    def setUp(self):
        self.master, self.slave = os.openpty()
        self.addCleanup(os.close, self.master)
        self.addCleanup(os.close, self.slave)
        self.session = Mock(done=False, capacity=1, next_part=0, completed=0, gaps=0)

    def start(self, raw=True):
        if raw:
            tty.setraw(self.slave)
        self.values = []
        self.thread = Thread(target=lambda: self.values.append(
            pty.serve(self.session, self.slave, self.slave)), daemon=True)
        self.thread.start()

    def send(self, seq, data='', digest=None):
        frame = dict(seq=seq, data=data, sha256=digest or sha256(data.encode()).hexdigest())
        line = json.dumps(frame).encode()+b'\n'
        while line:
            line = line[os.write(self.master,line):]

    def read(self, seq):
        data = b''
        while not data.endswith(b'\n'):
            self.assertTrue(select([self.master], [], [], 3)[0])
            data += os.read(self.master, 32768)
            self.assertLessEqual(len(data),32768)
        frame = json.loads(data)
        self.assertEqual(frame['seq'],seq)
        self.assertEqual(frame['sha256'], sha256(frame['data'].encode()).hexdigest())
        return frame['data']

    def done(self, success):
        self.thread.join(4)
        self.assertEqual(self.values,[success])
        self.session.close.assert_called()

    def test_nonraw_refused(self):
        self.start(False)
        self.done(False)

    def test_corrupt_frame(self):
        self.start()
        self.send(1,'fake','0'*64)
        self.done(False)

    def test_replay(self):
        self.start()
        self.send(1)
        self.read(1)
        self.send(1)
        self.done(False)

    def test_bounded_bidirectional_fragmentation(self):
        def worker(session, source, sink):
            data = b''
            while len(data) < 32000:
                block = os.read(source,4096)
                if not block:
                    return
                data += block
            while data:
                data = data[os.write(sink, data):]

        with patch.object(pty,'run',worker):
            self.start()
            payload = 'z'*32000
            self.send(1,payload)
            result = self.read(1)
            for seq in range(2,40):
                if len(result) >= len(payload):
                    break
                self.send(seq)
                result += self.read(seq)
            self.assertEqual(result,payload)
            os.write(self.master,b'?\n!\n')
            self.done(True)


if __name__ == '__main__':
    unittest.main()
