"""No service, media tools or account access. Exercise the exact outer framing."""
import base64
import hashlib
import json
from pathlib import Path
import runpy
from time import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / 'scripts/dot-voice-build'
Port = runpy.run_path(str(BUILD / 'short.py'))['Port']
HELPER = runpy.run_path(str(BUILD / 'rehearse.py'))
SAMPLE = (ROOT / 'whatsapp_mcp/audio_check_wide.ogg').read_bytes()
ANCHOR = 'fe5e6363a56ebef074bdf3c2250f94e3add4c296320b210ea4985c4854461c4f'


class TestPort(unittest.TestCase):
    def setUp(self):
        self.frames = []
        self.seen = []
        self.port = Port(dict(HELPER, receive=lambda *_: self.frames.pop(0)), int(time())+300)
        Port.__call__.__globals__['emit'] = self.seen.append

    def page(self, i, raw, bad=False):
        digest = hashlib.sha256(raw).hexdigest()
        reply = dict(byte_count=len(raw), audio_base64=base64.b64encode(raw).decode(),
                     chunk_sha256='a'*64 if bad else digest, part_bytes=len(raw), part_sha256=digest)
        body = json.dumps(reply)
        for start in range(0, len(body), 32000):
            self.frames.append(f'{i}:{start//32000}:' + ('+' if start+32000 < len(body) else '=')
                               + body[start:start+32000] + '\n')
        self.assertEqual(self.port(dict(op='fixture', page=i) if i < 2 else dict(op='read')), reply)
        self.assertFalse(self.frames)

    def test_proof(self):
        self.page(0, SAMPLE[:196608])
        self.page(1, SAMPLE[196608:])
        with self.assertRaises(ValueError):
            self.port(dict(op='read'))
        self.port.observe('P\n', json.dumps(dict(state='public_result', reads=2, checks=2,
                                                reports=1, phrase_sha256=ANCHOR)))
        self.page(2, b'a'*13978)
        self.assertEqual(self.seen[-1]['phrase_sha256'], ANCHOR)
        self.assertTrue(self.seen[-1]['public_closed'])
        self.frames.append('3:0:={}\n')
        self.port(dict(op='verify', part_sha256=self.port.digest))
        self.assertEqual(self.seen[-1]['byte_count'], 13978)

    def test_wrong_digest(self):
        with self.assertRaises(ValueError):
            self.page(0, SAMPLE[:196608], True)

    def test_reorder_abort_duplicate_and_expiry(self):
        for frame in ['0:1:={}\n','!\n','0:0:={"a":0,"a":1}\n']:
            self.frames.append(frame)
            with self.assertRaises(ValueError):
                self.port(dict(op='fixture', page=0))
        self.port.limit = 0
        with self.assertRaises(ValueError):
            self.port(dict(op='fixture', page=0))

    def test_pins(self):
        for name, digest in json.loads((BUILD / 'short-pins.json').read_text()).items():
            self.assertEqual(hashlib.sha256((ROOT / 'clients' / name).read_bytes()).hexdigest(), digest)


if __name__ == '__main__':
    unittest.main()
