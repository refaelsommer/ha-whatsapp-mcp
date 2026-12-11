"""Exercise the shipped ffmpeg decoder using a generated, offline voice-note fixture."""
import base64
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "whatsapp_mcp"))
import voice_transcription as voice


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
                result = voice.transcribe(self.audio(self.ogg), language)
                pcm, selected_language = recognize.call_args.args
                self.assertEqual(selected_language, language)
                self.assertEqual(len(pcm), voice.PCM_BYTES_PER_SECOND // 4)
                self.assertTrue(any(pcm))
                self.assertIs(result, recognize.return_value)

    def test_malformed_worker_audio_has_a_stable_error(self):
        for content in (None, [None], [{"type": "audio", "data": "א"}], self.audio(b"") * 2):
            with self.subTest(content=content), self.assertRaisesRegex(
                voice.TranscriptionError, "^AUDIO_UNAVAILABLE$"
            ):
                voice.transcribe(content, "auto")

    def test_decoder_errors_release_capacity(self):
        with patch.object(voice, "capacity", voice.BoundedSemaphore(1)), patch.object(voice, "recognize") as recognize:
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
