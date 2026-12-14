"""Bounded private framing and failure checks using anonymous pipes."""
import json
import os
from pathlib import Path
import sys
from threading import Thread
from time import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'clients'), str(ROOT/'whatsapp_mcp')]
from dot_voice_bridge import FRAME_LIMIT, run
from dot_voice_parallel import ParallelSession
from voice_audio import chunk


class Frames(unittest.TestCase):
    def setUp(self):
        src, write = os.pipe()
        read, sink = os.pipe()
        self.tx = os.fdopen(write, 'wb', buffering=0)
        self.rx = os.fdopen(read, 'rb')
        self.session = ParallelSession('unused', {}, 'en', width=8)
        self.thread = Thread(target=run, args=(self.session,src,sink), daemon=True)
        self.thread.start()
        self.addCleanup(self.cleanup, src, sink)
        self.first = self.receive()
        self.assertEqual(self.first, dict(op='read',id=1,part=0,byte_offset=0))

    def cleanup(self, src, sink):
        self.tx.close()
        self.thread.join(3)
        self.rx.close()
        os.close(src)
        os.close(sink)
        self.assertFalse(self.thread.is_alive())

    def receive(self):
        import select
        self.assertTrue(select.select([self.rx], [], [], 4)[0])
        return json.loads(self.rx.readline())

    def failed(self, reason=None):
        reply = self.receive()
        self.assertEqual(set(reply), {'op','stage'})
        self.assertEqual(reply['op'], 'failed')
        if reason:
            self.assertEqual(reply['stage'], reason)
        self.assertIsNone(self.session._child)

    def test_eof_aborts_without_readmission(self):
        self.tx.close()
        self.failed()

    def test_malformed(self):
        self.tx.write(b'{"unexpected":"sensitive fake text"}\n')
        self.failed()

    def test_unknown_correlation(self):
        self.tx.write(b'{"id":2,"reply":{}}\n')
        self.failed()

    def test_no_newline(self):
        self.tx.write(b'x' * (FRAME_LIMIT + 1))
        self.failed()

    def test_split_expired_page(self):
        page = chunk(b'fixture',0)
        page.update(part=0, parts=1, part_start_ms=0, part_end_ms=1000, lease_expires=time()-1, window=8)
        data = json.dumps(dict(id=1,reply=page)).encode() + b'\n'
        for i in range(0,len(data),7):
            self.tx.write(data[i:i+7])
        self.failed('lease_deadline')

    def test_tampered_page(self):
        page = chunk(b'fixture',0)
        page.update(part=0, parts=1, part_start_ms=0, part_end_ms=1000, lease_expires=time()+180, window=8,
                    part_sha256='0'*64)
        self.tx.write(json.dumps(dict(id=1,reply=page)).encode()+b'\n')
        self.failed('integrity')


if __name__ == '__main__':
    unittest.main()
