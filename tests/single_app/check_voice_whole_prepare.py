"""Opt-in whole recordings, tested offline against an in-memory worker."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
import voice_audio as audio
import voice_transcription as voice
from check_voice_audio import response_client, tone


def speech(seconds, *, channels=1, bitrate='24k'):
    # Generate exact-duration notes from the packaged public speech sample.
    fixture = Path(audio.__file__).with_name('audio_check.ogg')
    return subprocess.check_output([
        'ffmpeg', '-nostdin', '-v', 'error', '-stream_loop', '-1', '-i', str(fixture),
        '-t', str(seconds), '-ac', str(channels), '-c:a', 'libopus', '-b:a', bitrate,
        '-vbr', 'off', '-metadata', 'title=discard-global', '-metadata:s:a', 'artist=discard-stream',
        '-f', 'ogg', 'pipe:1'], timeout=30)


def decode(clip):
    return subprocess.check_output([
        'ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-f', 'ogg', '-i', 'pipe:0',
        '-ac', '1', '-ar', '16000', '-f', 's16le', 'pipe:1'], input=clip, timeout=30)


class WholeNote(unittest.TestCase):
    def prepare(self, data, mime='audio/ogg', *, encoded=False):
        client = response_client(data, mime)
        progress = []
        with patch.object(audio, '_encode', wraps=audio._encode) as encode, \
                patch.object(voice, 'recognize', side_effect=AssertionError('HA ASR')), \
                patch.object(audio, 'pcm_parts', side_effect=AssertionError('split')):
            clips = audio.prepare_whole(client, 'self', 'voice', download_progress=lambda n, t: progress.append((n, t)))
        self.assertIsInstance(clips, tuple)
        clip, = clips
        self.assertIsInstance(clip, audio.PreparedClip)
        self.assertEqual(clip.start_ms, 0)
        self.assertLessEqual(len(clip), 500 * 1024)
        self.assertEqual(encode.call_count, int(encoded))
        client.connection.return_value.request.assert_called_once()
        self.assertEqual(progress[0], (0, len(data)))
        self.assertEqual(progress[-1], (len(data), len(data)))
        info = json.loads(subprocess.check_output([
            'ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', '-i', 'pipe:0'],
            input=clip, timeout=10))
        stream, = info['streams']
        self.assertEqual((stream['codec_name'], stream['channels']), ('opus', 1))
        self.assertFalse(stream.get('tags'))
        self.assertFalse(info['format'].get('tags'))
        self.assertNotIn(b'discard-', clip)
        return clip

    def test_remux_preserves_samples_without_tags_or_trailing_bytes(self):
        data = speech(11)
        self.assertIn(b'discard-stream', data)
        self.assertIn(b'discard-global', data)
        clip = self.prepare(data + b'discard-unused-trailer', None)
        self.assertEqual(clip.end_ms, 11000)
        self.assertEqual(decode(clip), decode(data))

    def test_two_minutes_one_part_even_across_transport_pages(self):
        data = speech(120)
        clip = self.prepare(data)
        self.assertEqual(clip.end_ms, 120000)
        self.assertEqual(decode(clip), decode(data))
        first = audio.chunk(clip, 0, audio.WIDE_CHUNK_BYTES)
        second = audio.chunk(clip, first['next_byte_offset'], audio.WIDE_CHUNK_BYTES)
        self.assertFalse(first['part_complete'])
        self.assertTrue(second['part_complete'])
        self.assertNotIn('next_byte_offset', second)
        raw = b''
        for page in (first, second):
            self.assertEqual((page['part_start_ms'], page['part_end_ms']), (0, 120000))
            block = base64.b64decode(page['audio_base64'], validate=True)
            self.assertEqual(hashlib.sha256(block).hexdigest(), page['chunk_sha256'])
            self.assertEqual(hashlib.sha256(clip).hexdigest(), page['part_sha256'])
            raw += block
        self.assertEqual(clip, raw)

    def test_fallback_transcodes_bounded_audio_once(self):
        for label, data, mime, duration in (
            ('stereo', speech(11, channels=2), 'audio/opus', 11),
            ('wav', tone('wav', 'pcm_s16le'), 'audio/wav', 1),
            ('high bitrate', speech(40, bitrate='128k'), 'audio/ogg', 40),
        ):
            with self.subTest(label=label):
                clip = self.prepare(data, mime, encoded=True)
                self.assertEqual(clip.end_ms, duration * 1000)
                self.assertEqual(len(decode(clip)), duration * voice.PCM_BYTES_PER_SECOND)

    def test_mismatched_copy_uses_original_pcm_without_refetch(self):
        data, other = speech(11), speech(5)
        run = subprocess.check_output

        def different_clip(args, **kwargs):
            return other if 'copy' in args else run(args, **kwargs)

        with patch.object(subprocess, 'check_output', side_effect=different_clip):
            clip = self.prepare(data, encoded=True)
        self.assertEqual(len(decode(clip)), 11 * voice.PCM_BYTES_PER_SECOND)

    def test_revocation_during_download_prevents_decode(self):
        client = response_client(speech(11), 'audio/ogg')

        def revoked(received, total):
            if received:
                raise voice.TranscriptionError('READ_NOT_GRANTED')

        with patch.object(voice, '_decode') as decode_audio:
            with self.assertRaisesRegex(voice.TranscriptionError, '^READ_NOT_GRANTED$'):
                audio.prepare_whole(client, 'self', 'voice', download_progress=revoked)
            decode_audio.assert_not_called()
            client.connection.return_value.request.assert_called_once()

    def test_reject_overflow_and_invalid_sources_before_copy_or_encoding(self):
        for data, mime, length, error in (
            (speech(120.01), 'audio/ogg', None, 'AUDIO_DURATION_UNSUPPORTED'),
            (tone('mp4', 'aac', video=True), 'audio/mp4', None, 'AUDIO_SINGLE_STREAM_REQUIRED'),
            (b'bad', 'image/jpeg', None, 'AUDIO_FORMAT_UNSUPPORTED'),
            (b'bad', 'audio/ogg', 10, 'AUDIO_INCOMPLETE'),
        ):
            client = response_client(data, mime, length)
            with self.subTest(error=error), patch.object(audio, '_encode') as encode, \
                    patch.object(audio, '_remux') as remux:
                with self.assertRaisesRegex(voice.TranscriptionError, '^' + error + '$'):
                    audio.prepare_whole(client, 'self', 'voice')
                client.connection.return_value.request.assert_called_once()
                remux.assert_not_called()
                encode.assert_not_called()


if __name__ == '__main__':
    unittest.main()
