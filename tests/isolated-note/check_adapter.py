"""Offline format regression only. No inference, service or credential access."""
from hashlib import sha256
import base64
import json
from unittest.mock import Mock
from pathlib import Path
import shutil
import sys
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / path) for path in ('tests/isolated-note', 'tests/single_app',
                                               'whatsapp_mcp', 'clients')]
from check_native_note import audio, speech
import dot_voice_note as note
import dot_voice_whole as whole
from voice_pipeline import Failure


class Contract(unittest.TestCase):
    def test_paired_instruction_rehearsal(self):
        from automation_state import encode, AUTOMATION_RECORD_BYTES
        root = Path(__file__).parent
        delta = (root/'dot-253-appendix.md').read_text()
        self.assertIn(sha256((root/'note.sha256').read_bytes()).hexdigest(), delta)
        def pack(record):
            return encode(record, AUTOMATION_RECORD_BYTES)
        native = 'fixture owner rules'
        original = dict(instructions=native, extensions={'existing':True}, routes=['synthetic'])
        saved = pack(original)
        def stage(active, portable):
            if active != portable['instructions'] or delta in active:
                raise ValueError('stale or already applied')
            return active + delta, pack(dict(portable, instructions=active+delta))
        proposed, record = stage(native,json.loads(saved))
        self.assertEqual(json.loads(record)['instructions'],proposed)
        self.assertEqual(pack(dict(json.loads(record),instructions=proposed.removesuffix(delta))),saved)
        for stale in (native+' changed', proposed):
            with self.assertRaises(ValueError):
                stage(stale,json.loads(record))
        with self.assertRaises(ValueError):
            stage(native,dict(original,padding='x'*AUTOMATION_RECORD_BYTES))

    def test_index(self):
        for row in Path(note.__file__).with_name('note.sha256').read_text().splitlines():
            digest, name = row.split()
            base = ROOT / 'whatsapp_mcp' if name.endswith('.ogg') else Path(note.__file__).parent
            self.assertEqual(sha256((base / name).read_bytes()).hexdigest(), digest)

    def test_single_reply_frames(self):
        digest = '1'*64
        mixed = 'שלום world 😀\n' * 700
        for text in ('a'*6988, 'א'*6988, 'a'+'😀'*8189,
                     *(mixed[:size] for size in (6988, 8189, 8190))):
            with self.subTest(length=len(text)):
                port = note.Port('a'*32, int(time.time())+300)
                frames, output = [], bytearray()

                def send(fd, raw):
                    self.assertEqual(fd, 1)
                    self.assertLessEqual(len(raw), 15000)
                    item = json.loads(raw)
                    frames.append(item)
                    if item['state'] == 'text_block':
                        self.assertEqual(item['byte_offset'], len(output))
                        output.extend(base64.b64decode(item['data'], validate=True))

                def ack(*args):
                    port.seq += 1
                    return dict(text_sha256=sha256(text.encode()).hexdigest(),next_byte_offset=len(output))

                with patch.object(note, 'write', send), patch.object(port, 'receive', ack):
                    note.deliver(port, None, digest, text)
                final = frames[-1]
                self.assertTrue(final['closed'])
                self.assertEqual(final['state'], 'done')
                self.assertEqual(final['part_sha256'], digest)
                if output:
                    self.assertEqual(len(output), final['total'])
                    self.assertEqual(sha256(output).hexdigest(), final['text_sha256'])
                    self.assertEqual(output.decode(), text)
                else:
                    self.assertEqual(final['text'], text)
        port = Mock()
        port.receive.return_value = dict(text_sha256='0'*64, next_byte_offset=0)
        with self.assertRaises(note.Refused):
            note.deliver(port, None, digest, 'א'*6988)
        self.assertEqual(port.emit.call_count, 1)

    def test_boundaries(self):
        for seconds in (11, 300, 420, 421):
            with self.subTest(seconds=seconds):
                data = speech(seconds)
                clip = audio.PreparedClip(data, 0, seconds * audio.PCM_BYTES_PER_SECOND)
                pages = [dict(audio.chunk(clip, offset, note.PAGE), part=0, parts=1,
                              lease_expires=int(time.time())+300, gaps=0)
                         for offset in range(0, len(data), note.PAGE)]
                self.assertEqual(len(pages), {11: 1, 300: 5, 420: 7, 421: 7}[seconds])
                if seconds == 420:
                    for invalid in (dict(part_bytes=whole.MAX_BYTES+1), dict(part_end_ms=300000)):
                        with self.assertRaisesRegex(note.Refused, 'part_bytes'):
                            note.Note().add(dict(pages[0], **invalid))
                if seconds == 421:
                    with self.assertRaisesRegex(note.Refused, 'part_end_ms'):
                        note.Note().add(pages[0])
                    # Even a consistent metadata lie must fail on the real decoded length.
                    for page in pages:
                        page['part_end_ms'] = 420000
                item = note.Note()
                for index, page in enumerate(pages):
                    self.assertEqual(item.add(page), index == len(pages)-1)
                self.assertEqual(bytes(item.data), data)
                with patch.object(whole.worker, '_recognize', return_value='mock') as infer, \
                     patch.object(whole.worker, '_load_model', return_value=object()) as load:
                    def run():
                        return whole.recognize(bytes(item.data), digest=item.digest,
                                               duration_ms=item.duration, model_dir=None,
                                               model_hashes=None, ffmpeg=shutil.which('ffmpeg'),
                                               deadline=time.monotonic()+90)
                    if seconds == 421:
                        with self.assertRaisesRegex(Failure, 'duration'):
                            run()
                        load.assert_not_called()
                        infer.assert_not_called()
                    else:
                        self.assertEqual(run().text, 'mock')
                        load.assert_called_once()
                        infer.assert_called_once()
                        self.assertEqual(len(infer.call_args.args[1]), seconds*32000)


if __name__ == '__main__':
    unittest.main()
