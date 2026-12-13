"""Synthetic voice blocks must remain playable independently without any recognizer."""
from http.client import HTTPResponse
import io
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "whatsapp_mcp"))
import voice_audio
import voice_transcription as voice


def worker(seconds):
    data = subprocess.check_output([
        'ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
        f'sine=frequency=440:sample_rate=16000:duration={seconds}',
        '-c:a', 'libopus', '-compression_level', '0', '-b:a', '24k', '-vbr', 'off',
        '-frame_duration', '60', '-f', 'ogg', 'pipe:1'], timeout=90)
    sock = Mock()
    sock.makefile.return_value = io.BytesIO(
        f'HTTP/1.1 200 OK\r\nX-Media-Type: audio/ogg; codecs=opus\r\nContent-Length: {len(data)}\r\n\r\n'.encode() + data)
    response = HTTPResponse(sock)
    response.begin()
    client = Mock(token='fixture')
    client.connection.return_value.getresponse.return_value = response
    return client


class DirectVoiceTests(unittest.TestCase):
    def test_independent_blocks_cover_entire_voice_once(self):
        for seconds, count in [(1, 1), (300, 20), (2700, 20)]:
            with self.subTest(seconds=seconds), patch.object(voice, 'recognize') as recognize:
                client = worker(seconds)
                clips = voice_audio.prepare(client, 'example@g.us', 'voice')
                client.connection.return_value.request.assert_called_once()
                client.connection.return_value.close.assert_called_once()
                recognize.assert_not_called()
                self.assertIsInstance(clips, tuple)
                self.assertEqual(len(clips), count)
                total = 0
                for clip in clips:
                    self.assertLessEqual(len(clip), 500 * 1024)
                    self.assertIn(b'OpusHead', clip[:100])
                    pcm = subprocess.check_output([
                        'ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-f', 'ogg', '-i', 'pipe:0',
                        '-ac', '1', '-ar', '16000', '-f', 's16le', 'pipe:1'], input=clip, timeout=30)
                    self.assertTrue(any(pcm))
                    total += len(pcm)
                    self.assertAlmostEqual(len(pcm) / voice.PCM_BYTES_PER_SECOND, seconds / count, delta=2)
                self.assertEqual(total, seconds * voice.PCM_BYTES_PER_SECOND)

    def test_over_limit_rejected_before_encoding(self):
        with patch.object(voice_audio, '_encode') as encode:
            with self.assertRaisesRegex(voice.TranscriptionError, 'AUDIO_DURATION_UNSUPPORTED'):
                voice_audio.prepare(worker(2701), 'example@g.us', 'voice')
            encode.assert_not_called()

    def test_encode_errors_do_not_release_partial_or_oversized_output(self):
        with patch.object(subprocess, 'check_output') as encoder:
            for data in (b'', b'OggS' + bytes(voice_audio.MAX_CLIP_BYTES)):
                encoder.return_value = data
                with self.assertRaisesRegex(voice.TranscriptionError, 'AUDIO_ENCODE_FAILED'):
                    voice_audio._encode(b'fixture')
            encoder.side_effect = subprocess.TimeoutExpired('ffmpeg', 30)
            with self.assertRaisesRegex(voice.TranscriptionError, 'AUDIO_ENCODE_TIMEOUT'):
                voice_audio._encode(b'fixture')


if __name__ == '__main__':
    unittest.main()
