"""Offline transport experiment. Native recognition and WhatsApp are test doubles."""
from base64 import b64decode
from hashlib import sha256
from pathlib import Path
import subprocess
import unittest
from unittest.mock import Mock, patch

from check_voice_audio import response_client, voice_audio as audio, voice


def speech(seconds):
    return subprocess.check_output([
        'ffmpeg', '-nostdin', '-v', 'error', '-stream_loop', '-1', '-i',
        str(Path(audio.__file__).with_name('audio_check.ogg')), '-t', str(seconds),
        '-c:a', 'libopus', '-b:a', '24k', '-vbr', 'off', '-f', 'ogg', 'pipe:1'
    ], timeout=30)


def simulate(clip, native, finish, current, origin):
    """Fake host. The trusted original scope includes the quote and lease."""
    def check():
        if current() != origin:
            raise PermissionError

    check()
    if native is None:
        raise RuntimeError('native unavailable')
    data = bytearray()
    while len(data) < len(clip):
        check()
        page = audio.response(audio.chunk(clip, len(data), audio.WIDE_CHUNK_BYTES))['structuredContent']
        fragment = b64decode(page['audio_base64'], validate=True)
        if (page['byte_offset'] != len(data) or page['byte_count'] != len(fragment)
                or not fragment or sha256(fragment).hexdigest() != page['chunk_sha256']
                or page['part_bytes'] != len(clip) or page['part_sha256'] != sha256(clip).hexdigest()):
            raise ValueError
        data.extend(fragment)
        if page['part_complete'] != (len(data) == len(clip)):
            raise ValueError
    if data != clip:
        raise ValueError
    check()
    result = native(bytes(data))
    check()
    finish(origin[0], result)


class SingleNote(unittest.TestCase):
    origin = ('fictional-self', 'quote', 'generation', 'lease')

    def setUp(self):
        guard = patch.object(voice, 'recognize', side_effect=AssertionError('unexpected provider'))
        self.addCleanup(guard.stop)
        guard.start()

    def test_speech(self):
        for seconds in (11, 30, 60, 299, 300, 301, 420, 421):
            with self.subTest(seconds=seconds):
                client = response_client(speech(seconds), 'audio/ogg')
                if seconds > 420:
                    clips = audio.prepare(client, *self.origin[:2], whole_short=True)
                    self.assertEqual(len(clips), 20)
                    self.assertEqual(clips[-1].end_ms, seconds * 1000)
                    client.connection.assert_called_once()
                    continue
                with patch.object(audio, 'pcm_parts', side_effect=AssertionError('split')):
                    clip, = audio.prepare(client, *self.origin[:2], whole_short=True)
                client.connection.assert_called_once()
                self.assertEqual((clip.start_ms, clip.end_ms), (0, seconds * 1000))
                if seconds == 420:
                    self.assertGreater(len(clip), audio.NOTE_BYTES)
                    self.assertLessEqual(len(clip), audio.EXTENDED_NOTE_BYTES)
                expected = dict(language='en', transcript='synthetic beginning through end')
                native, finish = Mock(return_value=expected), Mock()
                simulate(clip, native, finish, lambda: self.origin, self.origin)
                native.assert_called_once_with(bytes(clip))
                decoded = subprocess.check_output([
                    'ffmpeg', '-v', 'error', '-xerror', '-i', 'pipe:0', '-ar', '16000',
                    '-ac', '1', '-f', 's16le', 'pipe:1'
                ], input=native.call_args.args[0], timeout=30)
                self.assertEqual(len(decoded), seconds * 32000)
                finish.assert_called_once_with(self.origin[0], expected)

    def test_scope_and_cancellation(self):
        clip = b'x' * (audio.WIDE_CHUNK_BYTES + 1)
        for lost in (None, ('other', *self.origin[1:]), ('fictional-self', 'other', *self.origin[2:]),
                     (*self.origin[:2], 'revoked', 'lease'), (*self.origin[:3], 'expired')):
            for stage in range(5):
                native, finish = Mock(), Mock()
                current = Mock(side_effect=[self.origin] * stage + [lost])
                with self.assertRaises(PermissionError):
                    simulate(clip, native, finish, current, self.origin)
                self.assertEqual(native.call_count, int(stage == 4))
                finish.assert_not_called()

    def test_missing_capability(self):
        finish = Mock()
        with self.assertRaisesRegex(RuntimeError, 'native unavailable'):
            simulate(b'x', None, finish, lambda: self.origin, self.origin)
        finish.assert_not_called()


if __name__ == '__main__':
    unittest.main()
