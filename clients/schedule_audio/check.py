"""Synthetic transport and real FFmpeg decode. No account, network or ASR calls."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from time import monotonic
import unittest
from unittest.mock import Mock, patch

import build

INDEX = '3e80aeacf7965fbe1b4d9f29566154c56c61ae410d5dc58b8464f0dc714545ea'
PUBLIC = build.verified('audio_check_wide.ogg')


def setUpModule():
    directory = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(directory.cleanup)
    app = Path(directory.name) / 'app'
    if build.build(app) != INDEX:
        raise ValueError('index')
    sys.path[:0] = [str(app), str(build.ROOT / 'clients'), str(build.ROOT / 'whatsapp_mcp')]
    global note, whole
    import dot_voice_note as note
    import dot_voice_whole as whole


def pages(data, kind='audio', duration=0):
    for offset in range(0, len(data), note.PAGE):
        chunk = data[offset:offset + note.PAGE]
        yield dict(source_kind=kind, bytes=len(data), sha256=sha256(data).hexdigest(),
                   duration_ms=duration, byte_offset=offset,
                   audio_base64=b64encode(chunk).decode(), chunk_sha256=sha256(chunk).hexdigest())


class TestSchedule(unittest.TestCase):
    def test_pages(self):
        first, last = pages(PUBLIC, 'video', 35048)
        reader = note.Note()
        self.assertFalse(reader.add(first))
        for key, value in [('duration_ms', 0), ('duration_ms', 2700001), ('source_kind', 'audio'),
                           ('bytes', note.MAX_BYTES + 1), ('chunk_sha256', '1' * 64),
                           ('byte_offset', 0), ('extra', 2), ('sha256', '2' * 64)]:
            with self.assertRaises(note.Refused):
                reader.add(dict(last, **{key: value}))
        self.assertTrue(reader.add(last))
        self.assertEqual(reader.data, PUBLIC)
        with self.assertRaises(note.Refused):
            reader.add(last)

    def test_output_requires_live_permission(self):
        digest = sha256(PUBLIC).hexdigest()
        service = Mock()
        def isolated_child(service, config, language, end, acquire, *, warm=False):
            data, duration, pin = acquire()
            self.assertEqual((bytes(data), pin), (PUBLIC, digest))
            self.assertEqual(duration, 0 if warm else 35048)
            return dict(metrics={}, text='Synthetic schedule' if warm else
                        "The green bus arrived at seven o'clock.")
        for stage in ('recognize', 'release', None):
            port = Mock()
            port.receive.side_effect = [*pages(PUBLIC),
                dict(allow='recognize', sha256='0' * 64 if stage == 'recognize' else digest),
                dict(allow='release', sha256='0' * 64 if stage == 'release' else digest)]
            with patch.object(note, 'run_child', side_effect=isolated_child):
                if stage:
                    self.assertRaises(note.Refused, note.operate, port, service, {}, 'pin', 'auto')
                else:
                    note.operate(port, service, {}, 'pin', 'auto')
            states = [call.args[0] for call in port.emit.call_args_list]
            self.assertEqual(states.count('done'), int(not stage))
            self.assertEqual(states.count('recognized'), int(stage != 'recognize'))

    def test_bounded_decode(self):
        def recognize(data, duration=0):
            return whole.recognize(data, digest=sha256(data).hexdigest(), duration_ms=duration,
                                   model_dir=None, model_hashes=None, ffmpeg=shutil.which('ffmpeg'),
                                   deadline=monotonic() + 900, warmed=object())
        with patch.object(whole.worker, '_recognize', return_value='mock') as asr:
            self.assertAlmostEqual(recognize(PUBLIC, 35048).samples / 16000, 35.048, delta=.001)
            for data in (b'bad', PUBLIC + PUBLIC, PUBLIC[:-1]):
                self.assertRaises(whole.Failure, recognize, data)
            self.assertRaises(whole.Failure, recognize, PUBLIC, 1000)
            for seconds in (2700, 2701):
                data = subprocess.check_output([
                    'ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                    'anullsrc=r=16000:cl=mono', '-t', str(seconds), '-c:a', 'libopus',
                    '-b:a', '24k', '-vbr', 'off', '-f', 'ogg', 'pipe:1'], timeout=90)
                if seconds == 2700:
                    self.assertEqual(recognize(data).samples, 2700 * 16000)
                else:
                    self.assertRaises(whole.Failure, recognize, data)
            self.assertEqual(asr.call_count, 2)


if __name__ == '__main__':
    unittest.main()
