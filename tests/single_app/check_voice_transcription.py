"""Exercise the shipped ffmpeg decoder using a generated, offline voice-note fixture."""
import base64
from http.client import HTTPResponse
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "whatsapp_mcp"))
import voice_transcription as voice
import whisper_client


class VoiceNoteDecoderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ogg = subprocess.check_output([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
            "sine=frequency=440:duration=0.25", "-c:a", "libopus", "-f", "ogg", "pipe:1",
        ])

    def audio(self, data):
        return [{"type": "audio", "data": base64.b64encode(data).decode("ascii")}]

    def test_decodes_opus_to_whisper_pcm(self):
        for language in ("he", "en"):
            with self.subTest(language=language), patch.object(voice, "recognize") as recognize:
                recognize.return_value = dict(transcript="fixture", language=language)
                result = voice.transcribe(self.audio(self.ogg), language)
                pcm, selected_language = recognize.call_args.args
                self.assertEqual(selected_language, language)
                self.assertEqual(len(pcm), voice.PCM_BYTES_PER_SECOND // 4)
                self.assertTrue(any(pcm))
                self.assertIs(result, recognize.return_value)

    def stream(self, body, mime="audio/ogg; codecs=opus", length=None, status=200):
        size = len(body) if length is None else length
        headers = (f"HTTP/1.1 {status} Fixture\r\nContent-Type: application/octet-stream\r\n"
                   f"Content-Length: {size}\r\nX-Media-Type: {mime}\r\n\r\n")
        sock = Mock()
        sock.makefile.return_value = io.BytesIO(headers.encode() + body)
        response = HTTPResponse(sock)
        response.begin()
        client = Mock(token="fixture")
        conn = client.connection.return_value
        conn.getresponse.return_value = response
        return client

    def test_private_stream_checks_type_size_and_completeness_before_decode(self):
        for options, code in ((dict(mime="text/plain"), "AUDIO_FORMAT_UNSUPPORTED"),
                              (dict(status=404), "ATTACHMENT_UNAVAILABLE"),
                              (dict(status=429), "AUDIO_BUSY"),
                              (dict(status=422), "AUDIO_SOURCE_UNAVAILABLE_AT_WORKER"),
                              (dict(status=503), "AUDIO_DOWNLOAD_FAILED"),
                              (dict(length=800 * 1024 * 1024 + 1), "AUDIO_TOO_LARGE"),
                              (dict(length=len(self.ogg)+1), "AUDIO_INCOMPLETE")):
            with self.subTest(code=code), patch.object(voice, "recognize") as recognize:
                client = self.stream(self.ogg, **options)
                with self.assertRaisesRegex(voice.TranscriptionError, code):
                    voice.transcribe_stream(client, "example@g.us", "voice-note", "en")
                recognize.assert_not_called()
                client.connection.return_value.close.assert_called_once()

    def test_timeout_categories_are_stage_specific(self):
        client = Mock(token="fixture")
        client.connection.return_value.getresponse.side_effect = TimeoutError
        with self.assertRaisesRegex(voice.TranscriptionError, "^AUDIO_DOWNLOAD_TIMEOUT$"):
            voice.transcribe_stream(client, "example@g.us", "voice-note", "en")
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("ffmpeg", 60)):
            with self.assertRaisesRegex(voice.TranscriptionError, "^AUDIO_DECODE_TIMEOUT$"):
                voice.transcribe(self.audio(self.ogg), "en")
        with patch.object(whisper_client.socket, "create_connection", side_effect=TimeoutError):
            with self.assertRaisesRegex(voice.TranscriptionError, "^WHISPER_TIMEOUT$"):
                whisper_client.recognize(b"abc", "en")

    def test_chunk_gaps_disclosed_and_failed_recognition_never_yields_partial_success(self):
        samples = b"\0" * (45 * voice.PCM_BYTES_PER_SECOND)
        text = dict(transcript="Hello", language="en")
        no_speech = voice.TranscriptionError("NO_SPEECH_RECOGNIZED")
        coverage = []
        with patch.object(voice, "recognize", side_effect=[text, no_speech, text]):
            value = voice._recognize(io.BytesIO(samples), len(samples), "en", coverage.append)
            self.assertEqual(value["unrecognized_ranges_seconds"], [[15,30]])
            self.assertEqual(value["transcript"], "Hello\n\nHello")
            self.assertEqual(coverage, [33, 33, 66])
        progress = []
        with patch.object(voice, "recognize", side_effect=[text, voice.TranscriptionError("WHISPER_FAILED")]) as call:
            with self.assertRaisesRegex(voice.TranscriptionError, "^WHISPER_FAILED$"):
                voice._recognize(io.BytesIO(samples), len(samples), "en", progress.append)
            self.assertEqual(progress, [33])
            self.assertEqual(call.call_count, 2)

    def test_no_speech_is_terminal_without_any_recognized_text(self):
        for seconds, count in ((1, 1), (45, 3)):
            progress = []
            samples = bytes(seconds * voice.PCM_BYTES_PER_SECOND)
            with self.subTest(seconds=seconds), patch.object(
                voice, "recognize", side_effect=voice.TranscriptionError("NO_SPEECH_RECOGNIZED")
            ) as call:
                with self.assertRaisesRegex(voice.TranscriptionError, "^NO_SPEECH_RECOGNIZED$"):
                    voice._recognize(io.BytesIO(samples), len(samples), "auto", progress.append)
                self.assertEqual(call.call_count, count)
                self.assertNotIn(100, progress)

    def test_authorization_rechecked_before_remote_recognition_and_between_parts(self):
        denied = Mock(side_effect=voice.TranscriptionError("READ_NOT_GRANTED"))
        with patch.object(voice, "recognize") as call:
            with self.assertRaisesRegex(voice.TranscriptionError, "^READ_NOT_GRANTED$"):
                voice.transcribe_stream(self.stream(self.ogg), "example@g.us", "voice-note",
                                        "en", authorize=denied)
            call.assert_not_called()
        samples = bytes(45 * voice.PCM_BYTES_PER_SECOND)
        progress = []

        def authorize():
            if progress:
                raise voice.TranscriptionError("AUDIO_SOURCE_UNAVAILABLE")
            return True

        with patch.object(voice, "recognize", return_value=dict(transcript="fixture", language="he")) as call:
            with self.assertRaisesRegex(voice.TranscriptionError, "^AUDIO_SOURCE_UNAVAILABLE$"):
                voice._recognize(io.BytesIO(samples), len(samples), "auto", progress.append,
                                 authorize=authorize)
            self.assertEqual(progress, [33])
            call.assert_called_once()

    def test_forty_five_minute_boundary_and_ordered_progress(self):
        for seconds in (2700, 2701):
            ogg = subprocess.check_output([
                "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                "anullsrc=r=16000:cl=mono", "-t", str(seconds), "-c:a", "libopus",
                "-b:a", "24k", "-vbr", "off", "-compression_level", "0", "-frame_duration", "60",
                "-f", "ogg", "pipe:1",
            ], timeout=90)
            self.assertGreater(len(ogg), 4 * 1024 * 1024)
            client = self.stream(ogg)
            progress, lengths = [], []

            def recognize(pcm, language):
                self.assertEqual(language, "en")
                lengths.append(len(pcm))
                return dict(transcript=f"part {len(lengths)}", language=language)

            with self.subTest(seconds=seconds), patch.object(voice, "recognize", recognize):
                if seconds == 2700:
                    result = voice.transcribe_stream(client, "example@g.us", "voice-note", "en", progress.append)
                    self.assertEqual(progress, list(range(5, 101, 5)))
                    self.assertEqual(sum(lengths), seconds * voice.PCM_BYTES_PER_SECOND)
                    self.assertLessEqual(max(lengths), 137 * voice.PCM_BYTES_PER_SECOND)
                    self.assertEqual(result["transcript"], "\n\n".join(f"part {n}" for n in range(1, 21)))
                else:
                    with self.assertRaisesRegex(voice.TranscriptionError, "^AUDIO_DURATION_UNSUPPORTED$"):
                        voice.transcribe_stream(client, "example@g.us", "voice-note", "en", progress.append)
                    self.assertFalse(lengths)
                    self.assertFalse(progress)
                conn = client.connection.return_value
                conn.request.assert_called_once()
                args, kwargs = conn.request.call_args
                self.assertEqual(args[:2], ("POST", "/media-download"))
                self.assertEqual(json.loads(args[2]), dict(chat_jid="example@g.us", message_id="voice-note"))
                self.assertEqual(kwargs["headers"]["Authorization"], "Bearer fixture")
                conn.close.assert_called_once()

    def test_malformed_worker_audio_has_a_stable_error(self):
        for content in (None, [None], [{"type": "audio", "data": "א"}], self.audio(b"") * 2):
            with self.subTest(content=content), self.assertRaisesRegex(
                voice.TranscriptionError, "^AUDIO_UNAVAILABLE$"
            ):
                voice.transcribe(content, "auto")

    def test_decoder_errors_release_capacity(self):
        with patch.object(voice, "capacity", voice.BoundedSemaphore(1)), patch.object(voice, "recognize") as recognize:
            recognize.return_value = dict(transcript="fixture", language="en")
            with self.assertRaisesRegex(voice.TranscriptionError, "^AUDIO_DECODE_FAILED$"):
                voice.transcribe(self.audio(b"OggSbroken"), "en")
            with patch.object(voice, "MAX_SECONDS", 0), self.assertRaisesRegex(
                voice.TranscriptionError, "^AUDIO_DURATION_UNSUPPORTED$"
            ):
                voice.transcribe(self.audio(self.ogg), "en")
            recognize.assert_not_called()
            voice.transcribe(self.audio(self.ogg), "en")
            recognize.assert_called_once()


if __name__ == "__main__":
    unittest.main()
