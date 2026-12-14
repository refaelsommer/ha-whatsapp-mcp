"""Real FFmpeg with public/generated inputs only. No model, host access or credentials."""
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
from time import monotonic
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.extend((str(ROOT / 'clients'), str(ROOT / 'whatsapp_mcp')))
import dot_voice_whole as whole
from voice_pipeline import Failure, Result


FFMPEG = shutil.which('ffmpeg')
WIDE = (ROOT / 'whatsapp_mcp' / 'audio_check_wide.ogg').read_bytes()
WIDE_SHA = '2d6c573f05c293861d0af18856308c7fea3b775bcc79193fb2387128230bd2e5'


def generated(seconds):
    return subprocess.check_output(
        [FFMPEG, '-nostdin', '-v', 'error', '-f', 'lavfi',
         '-i', f'sine=frequency=330:duration={seconds}:sample_rate=16000', '-c:a', 'libopus',
         '-b:a', '24000', '-vbr', 'off', '-f', 'ogg', 'pipe:1'])


class WholeNote(unittest.TestCase):
    def setUp(self):
        load = patch.object(whole.worker, '_load_model', return_value=object())
        infer = patch.object(whole.worker, '_recognize', return_value='synthetic output')
        self.load, self.infer = load.start(), infer.start()
        self.addCleanup(load.stop)
        self.addCleanup(infer.stop)
        self.args = dict(digest=WIDE_SHA, duration_ms=35048, deadline=monotonic() + 60,
                         model_dir='/fixture', model_hashes={}, ffmpeg=FFMPEG)

    def recognize(self, data=WIDE, **changes):
        return whole.recognize(data, **(self.args | changes))

    def fails(self, category, data=WIDE, **changes):
        with self.assertRaisesRegex(Failure, '^' + category + '$'):
            self.recognize(data, **changes)

    def test_public_wide_one_whole_inference(self):
        timings = {}
        result = self.recognize(language='en', timings=timings)
        self.assertEqual(result, Result(0, 1, WIDE_SHA, 560770, 'synthetic output'))
        self.assertNotIn('synthetic output', repr(result))
        self.assertEqual(set(timings), {'decode_ms', 'model_ms', 'recognition_ms'})
        self.assertTrue(all(type(ms) is int and ms >= 0 for ms in timings.values()))
        self.load.assert_called_once_with('/fixture', {})
        self.infer.assert_called_once()
        model, pcm, language = self.infer.call_args.args
        self.assertIs(model, self.load.return_value)
        self.assertEqual((len(pcm), language), (1121540, 'en'))

    def test_warmed_engine_reused_once_after_input_validation(self):
        timings = {}
        model = whole.warm_model('/fixture', {}, self.args['deadline'], timings)
        self.assertEqual(set(timings), {'model_ms'})
        self.infer.assert_not_called()
        with patch.object(whole, '_decode') as decode:
            self.fails('integrity', warmed=model, digest='0' * 64)
            self.fails('lease_deadline', warmed=model, deadline=monotonic()-1)
            decode.assert_not_called()
        self.assertEqual(self.recognize(warmed=model, timings=timings).samples, 560770)
        self.assertEqual(set(timings), {'model_ms', 'decode_ms', 'recognition_ms'})
        self.load.assert_called_once()
        self.infer.assert_called_once()
        self.assertIs(self.infer.call_args.args[0], model)

    def test_warm_load_failure_and_late_result_are_terminal(self):
        self.load.return_value = None
        with self.assertRaisesRegex(Failure, '^model$'):
            whole.warm_model('/fixture', {}, self.args['deadline'], {})
        now = monotonic()
        with patch('voice_pipeline.monotonic', return_value=now) as clock:
            def slow_load(*args):
                clock.return_value = now + 62
                return object()
            self.load.side_effect = slow_load
            with self.assertRaisesRegex(Failure, '^lease_deadline$'):
                whole.warm_model('/fixture', {}, self.args['deadline'], {})
        self.assertEqual(self.load.call_count, 2)
        self.infer.assert_not_called()

    def test_short_auto_and_two_minute_boundary(self):
        for seconds, language in [(11, 'auto'), (120, 'he')]:
            with self.subTest(seconds=seconds):
                note = generated(seconds)
                result = self.recognize(note, digest=sha256(note).hexdigest(),
                                        duration_ms=seconds * 1000, language=language)
                self.assertEqual((result.parts, result.samples), (1, seconds * 16000))
                self.assertEqual(self.infer.call_args.args[-1], None if language == 'auto' else language)
        self.assertEqual((self.load.call_count, self.infer.call_count), (2, 2))

    def test_no_truncation_as_success(self):
        note = generated(122)
        self.fails('duration', note, digest=sha256(note).hexdigest(), duration_ms=120000)
        self.fails('duration', duration_ms=35046)
        self.fails('duration', duration_ms=35050)
        self.load.assert_not_called()

    def test_size_identity_language_and_deadline_before_decode(self):
        with patch.object(whole, '_decode') as decode:
            self.fails('size', b'')
            self.fails('size', b'x' * (500 * 1024 + 1))
            self.fails('size', bytearray(WIDE))
            self.fails('integrity', digest='0' * 64)
            self.fails('integrity', digest=WIDE_SHA.upper())
            self.fails('duration', duration_ms=True)
            self.fails('duration', duration_ms=120001)
            self.fails('decoder_path', ffmpeg='ffmpeg')
            self.fails('language', language='unknown')
            for deadline in (monotonic() - 1, monotonic() + 310, float('nan'), float('inf'), None):
                self.fails('lease_deadline', deadline=deadline)
            decode.assert_not_called()
        self.load.assert_not_called()

    def test_reject_malformed_chained_or_multiplexed_ogg(self):
        with patch.object(whole.subprocess, 'run') as decode:
            for invalid in (WIDE[:-1], WIDE + b'junk', WIDE + WIDE, WIDE[:47],
                            WIDE[:61] + b'bad!' + WIDE[65:], WIDE.replace(b'OpusHead', b'not_opus')):
                self.fails('format', invalid, digest=sha256(invalid).hexdigest())
            decode.assert_not_called()

    def test_bad_decoder_output_and_timeout(self):
        with patch.object(whole.subprocess, 'run') as decode:
            for pcm in (b'', b'odd', bytes(120 * 32000 + 2)):
                decode.return_value.stdout = pcm
                self.fails('duration')
            decode.side_effect = subprocess.TimeoutExpired(['hidden'], 1)
            self.fails('decode_timeout')
            decode.side_effect = OSError('private path')
            self.fails('decode')
            invocation = decode.call_args
            self.assertEqual(invocation.args[0][0], FFMPEG)
            self.assertEqual(invocation.kwargs['env'], {})
            self.assertEqual(invocation.kwargs['stderr'], subprocess.DEVNULL)
            self.assertIs(invocation.kwargs['input'], WIDE)
            self.assertLessEqual(invocation.kwargs['timeout'], 30)
        self.load.assert_not_called()

    def test_late_model_or_inference_discards_result(self):
        now = monotonic()
        for stage in (self.load, self.infer):
            with self.subTest(stage=stage is self.load), patch('voice_pipeline.monotonic', return_value=now) as clock:
                def expire(*args):
                    clock.return_value = now + 61
                    return 'late'
                stage.side_effect = expire
                self.fails('lease_deadline')
                stage.side_effect = None
                if stage is self.load:
                    self.infer.assert_not_called()
        self.infer.assert_called_once()

    def test_fail_closed_without_retry_or_diagnostics(self):
        self.load.side_effect = OSError('secret path')
        self.fails('model')
        self.infer.assert_not_called()
        self.load.side_effect = None
        self.infer.side_effect = Failure('recognition_resource')
        self.fails('recognition_resource')
        self.infer.assert_called_once()
        self.infer.side_effect = ValueError('private text')
        self.fails('recognition')
        self.infer.side_effect = None
        self.infer.return_value = '  '
        self.fails('no_speech')
        self.infer.return_value = 'א' * 32769
        self.fails('result_size')


if __name__ == '__main__':
    unittest.main()
