"""Synthetic descriptor-only extraction. No account, network or recordings."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / 'whatsapp_mcp'))
import video_audio as video


class VideoAudio(unittest.TestCase):
    def clip(self, duration, *, sound=True, visual=True, second_track=False):
        source = tempfile.TemporaryFile()
        self.addCleanup(source.close)
        args = ['ffmpeg', '-nostdin', '-v', 'error']
        if visual:
            args += ['-f', 'lavfi', '-i', 'color=size=16x16:rate=1']
        if sound:
            args += ['-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=16000']
        if second_track:
            args += ['-map', '0:v', '-map', '1:a', '-map', '1:a']
        subprocess.run([*args, '-t', str(duration), '-threads', '1', '-c:v', 'mpeg4',
                        '-c:a', 'alac' if duration >= 2700 else 'aac', '-metadata', 'title=NOT_FOR_EXPORT', '-f', 'mp4',
                        '-fd', '1', 'fd:'], stdout=source, check=True, timeout=90)
        return source

    def check_audio(self, seconds):
        source = self.clip(seconds)
        with tempfile.TemporaryFile() as output:
            self.assertEqual(video.extract(source, output), seconds * 1000)
            self.assertEqual(output.tell(), 0)
            data = output.read()
            self.assertTrue(data.startswith(b'OggS'))
            self.assertNotIn(b'NOT_FOR_EXPORT', data)
            self.assertLess(len(data), video.MAX_AUDIO_BYTES)
            info = json.loads(subprocess.check_output(
                ['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,codec_name,channels',
                 '-of', 'json', 'pipe:0'], input=data, timeout=10))
            self.assertEqual(info['streams'], [dict(codec_type='audio', codec_name='opus', channels=1)])
            # Verify decoded duration independently, including Ogg end trimming.
            with tempfile.TemporaryFile() as decoded:
                subprocess.run(['ffmpeg', '-v', 'error', '-i', 'pipe:0', '-ar', '16000', '-f', 's16le',
                                'pipe:1'], input=data, stdout=decoded, timeout=60, check=True)
                self.assertEqual(decoded.tell(), seconds * 32000)

    def test_boundary(self):
        self.check_audio(2700)
        self.reject(self.clip(2701), 'AUDIO_DURATION_UNSUPPORTED')

    def test_trailing_index_and_pcm(self):
        self.check_audio(11)
        source = self.clip(3)
        source.seek(0)
        data = source.read()
        self.assertGreater(data.index(b'moov'), data.index(b'mdat'))
        with tempfile.TemporaryFile() as pcm:
            self.assertEqual(video.decode_pcm(source, pcm), 3 * 32000)
            self.assertEqual(pcm.tell(), 0)
            self.assertEqual(len(pcm.read()), 3 * 32000)

    def reject(self, source, error):
        with tempfile.TemporaryFile() as output:
            with self.assertRaisesRegex(video.TranscriptionError, '^' + error + '$'):
                video.extract(source, output)
            self.assertEqual(output.read(), b'')

    def test_bad_sources(self):
        self.reject(self.clip(1, sound=False), 'NO_AUDIO_STREAM')
        self.reject(self.clip(1, visual=False), 'VIDEO_AUDIO_FAILED')
        self.reject(self.clip(1, second_track=True), 'VIDEO_AUDIO_FAILED')
        with tempfile.TemporaryFile() as invalid:
            invalid.write(b'not an mp4 file')
            self.reject(invalid, 'VIDEO_AUDIO_FAILED')

    def test_actual_limit_independent_of_metadata(self):
        source = self.clip(3)
        with patch.object(video, 'MAX_SECONDS', 1), patch.object(video, '_probe', return_value={
                'duration': '1.0', 'codec_name': 'aac', 'sample_rate': '16000'}):
            self.reject(source, 'AUDIO_DURATION_UNSUPPORTED')


if __name__ == '__main__':
    unittest.main()
