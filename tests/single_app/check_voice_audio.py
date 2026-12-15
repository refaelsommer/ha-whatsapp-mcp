"""Synthetic voice blocks must remain playable independently without any recognizer."""
from base64 import b64decode
from hashlib import sha256
from http.client import HTTPResponse
import io
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "whatsapp_mcp"))
import voice_audio
import voice_transcription as voice
from worker_download import READ_BYTES


def worker(seconds):
    data = subprocess.check_output([
        'ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
        f'sine=frequency=440:sample_rate=16000:duration={seconds}',
        '-c:a', 'libopus', '-compression_level', '0', '-b:a', '24k', '-vbr', 'off',
        '-frame_duration', '60', '-f', 'ogg', 'pipe:1'], timeout=90)
    return response_client(data, 'audio/ogg; codecs=opus')


def response_client(data, mime, length=None):
    media = f'X-Media-Type: {mime}\r\n' if mime else ''
    size = len(data) if length is None else length
    sock = Mock()
    sock.makefile.return_value = io.BytesIO(
        f'HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\n{media}Content-Length: {size}\r\n\r\n'.encode() + data)
    response = HTTPResponse(sock)
    response.begin()
    client = Mock(token='fixture')
    client.connection.return_value.getresponse.return_value = response
    return client


def tone(container, codec, *, video=False, duration=1):
    # A seekable output produces ordinary phone-style MP4 with a trailing moov.
    with TemporaryDirectory() as directory:
        path = Path(directory) / 'recording'
        command = ['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                   f'sine=frequency=440:sample_rate=44100:duration={duration}']
        if video:
            command += ['-f', 'lavfi', '-i', 'color=size=32x32:duration=1', '-c:v', 'mpeg4']
        subprocess.run([*command, '-c:a', codec, '-f', container, str(path)], check=True, timeout=30)
        return path.read_bytes()


class DirectVoiceTests(unittest.TestCase):
    def test_wide_transport_and_default_fixture(self):
        for limit, digest in [(98304, voice_audio.CHECK_SHA256), (196608, voice_audio.WIDE_CHECK_SHA256)]:
            args = {} if limit == 98304 else {'byte_limit': limit}
            first = voice_audio.sample(args)['structuredContent']
            self.assertEqual(first['next_byte_offset'], limit)
            last = voice_audio.sample(dict(args, byte_offset=limit))['structuredContent']
            self.assertTrue(last['part_complete'])
            raw = b''
            for page in (first, last):
                data = b64decode(page['audio_base64'], validate=True)
                self.assertEqual(sha256(data).hexdigest(), page['chunk_sha256'])
                raw += data
            self.assertEqual(sha256(raw).hexdigest(), digest)
            pcm = subprocess.check_output(['ffmpeg','-v','error','-i','pipe:0','-ar','16000',
                                           '-ac','1','-f','s16le','pipe:1'], input=raw, timeout=10)
            self.assertEqual(len(pcm), voice_audio.CHECK_PCM_BYTES)
        with self.assertRaises(ValueError):
            voice_audio.sample({'byte_limit': 196609})

    def decode(self, clip):
        pcm = subprocess.check_output([
            'ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-f', 'ogg', '-i', 'pipe:0',
            '-ac', '1', '-ar', '16000', '-f', 's16le', 'pipe:1'], input=clip, timeout=30)
        self.assertTrue(any(pcm))
        return pcm

    def test_worker_audio_formats(self):
        for container, codec, mimes in (
            ('ogg', 'libopus', (None, 'application/octet-stream')),
            ('ipod', 'aac', ('audio/mp4', 'audio/x-m4a')),
            ('mp3', 'libmp3lame', ('audio/mpeg',)),
            ('wav', 'pcm_s16le', ('audio/wav',)),
            ('adts', 'aac', ('audio/aac',)),
            ('flac', 'flac', ('audio/flac',)),
            ('webm', 'libopus', ('audio/webm',)),
        ):
            duration = 12 if container == 'ipod' else 1
            data = tone(container, codec, duration=duration)
            if container == 'ipod':
                self.assertGreater(data.index(b'moov'), data.index(b'mdat') + 65536)
            for mime in mimes:
                with self.subTest(container=container, mime=mime), patch.object(voice, 'recognize') as recognize:
                    client = response_client(data, mime)
                    clip, = voice_audio.prepare(client, 'example@g.us', 'voice')
                    recognize.assert_not_called()
                    self.assertIn(b'OpusHead', clip[:100])
                    pcm = self.decode(clip)
                    self.assertAlmostEqual(len(pcm) / voice.PCM_BYTES_PER_SECOND, duration, delta=0.15)

    def test_video_only_on_explicit_direct_route(self):
        data = tone('mp4', 'aac', video=True)
        with patch.object(voice, 'recognize') as recognize:
            client = response_client(data, 'video/mp4')
            clip, = voice_audio.prepare(client, 'example@g.us', 'video', whole_short=True, video=True)
            self.assertIn(b'OpusHead', clip[:100])
            self.assertAlmostEqual(len(self.decode(clip)) / voice.PCM_BYTES_PER_SECOND, 1, delta=0.15)
            self.assertNotIn(b'ftyp', clip[:100])
            with self.assertRaisesRegex(voice.TranscriptionError, '^VIDEO_FORMAT_UNSUPPORTED$'):
                voice_audio.prepare(response_client(data, 'audio/mp4'), 'example@g.us', 'video', video=True)
            with self.assertRaisesRegex(voice.TranscriptionError, '^AUDIO_SINGLE_STREAM_REQUIRED$'):
                voice_audio.prepare(response_client(data, 'video/mp4'), 'example@g.us', 'video')
            recognize.assert_not_called()

    def test_reject_non_audio_and_truncation_before_encoding(self):
        audio = tone('ipod', 'aac')
        for case, data, mime, length, reason in (
            ('audio with video', tone('mp4', 'aac', video=True), 'audio/mp4', None, 'AUDIO_SINGLE_STREAM_REQUIRED'),
            ('html', b'<html>Unavailable</html>', 'application/octet-stream', None, 'AUDIO_CONTAINER_UNSUPPORTED'),
            ('image', b'P6\n1 1\n255\n\xff\x00\x00', 'audio/mpeg', None, 'AUDIO_CONTAINER_UNSUPPORTED'),
            ('playlist', b'#EXTM3U\n#EXTINF:1,tone\ntone.ogg\n', 'audio/aac', None, 'AUDIO_CONTAINER_UNSUPPORTED'),
            ('missing moov', audio[:audio.index(b'moov') - 4], 'audio/mp4', None, 'AUDIO_PROBE_FAILED'),
            ('short HTTP body', audio[:-12], 'audio/mp4', len(audio), 'AUDIO_INCOMPLETE'),
        ):
            with self.subTest(case=case), patch.object(voice_audio, '_encode') as encode:
                with self.assertRaisesRegex(voice.TranscriptionError, f'^{reason}$'):
                    voice_audio.prepare(response_client(data, mime, length), 'example@g.us', 'voice')
                encode.assert_not_called()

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
                    pcm = self.decode(clip)
                    total += len(pcm)
                    self.assertAlmostEqual(len(pcm) / voice.PCM_BYTES_PER_SECOND, seconds / count, delta=2)
                self.assertEqual(total, seconds * voice.PCM_BYTES_PER_SECOND)

    def test_long_recording_progress_and_verified_chunk_reassembly(self):
        seconds = 1176
        client = worker(seconds)
        size = client.connection.return_value.getresponse.return_value.length
        steps = []
        with patch.object(voice, 'recognize') as recognize:
            clips = voice_audio.prepare(
                client, 'example@g.us', 'voice',
                download_progress=lambda n, total: steps.append(('download', n, total)),
                encoded=lambda n, total: steps.append(('split', n, total)))
            recognize.assert_not_called()
        self.assertEqual(len(clips), 20)
        self.assertEqual(steps, [('download', n, size) for n in range(0, size, READ_BYTES)]
                         + [('download', size, size)]
                         + [('split', n, 20) for n in range(1, 21)])
        pcm_bytes = 0
        for index, clip in enumerate(clips):
            with self.subTest(part=index):
                self.assertGreater(len(clip), voice_audio.CHUNK_BYTES)
                assembled = bytearray()
                while len(assembled) < len(clip):
                    chunk = voice_audio.chunk(clip, len(assembled))
                    data = b64decode(chunk['audio_base64'], validate=True)
                    self.assertEqual(chunk['byte_offset'], len(assembled))
                    self.assertEqual(chunk['byte_count'], len(data))
                    self.assertGreater(len(data), 0)
                    self.assertEqual(chunk['chunk_sha256'], sha256(data).hexdigest())
                    self.assertEqual(chunk['part_bytes'], len(clip))
                    self.assertEqual(chunk['part_sha256'], sha256(clip).hexdigest())
                    assembled.extend(data)
                    self.assertEqual(chunk['part_complete'], len(assembled) == len(clip))
                    if chunk['part_complete']:
                        self.assertNotIn('next_byte_offset', chunk)
                    else:
                        self.assertEqual(chunk['next_byte_offset'], len(assembled))
                self.assertEqual(sha256(assembled).hexdigest(), chunk['part_sha256'])
                self.assertEqual(chunk['part_start_ms'],pcm_bytes*1000//voice.PCM_BYTES_PER_SECOND)
                pcm_bytes += len(self.decode(bytes(assembled)))
                self.assertEqual(chunk['part_end_ms'],pcm_bytes*1000//voice.PCM_BYTES_PER_SECOND)
        self.assertEqual(pcm_bytes, seconds * voice.PCM_BYTES_PER_SECOND)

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
