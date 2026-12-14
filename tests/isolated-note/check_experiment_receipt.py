"""No account, recognition or network access."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

from experiment_receipt import supervise


class ReceiptTest(unittest.TestCase):
    def test_terminal_evidence(self):
        metrics = dict(mock=False, seconds=1200, bytes=3000, cpu_s=60, maxrss_bytes=50,
                       preparation_s=10, job_s=50, decode_ms=8, model_ms=50, recognition_ms=30000,
                       reference_words=500, words=500, edits=1, wer=0.002, anchors=[True]*3,
                       text='withhold')
        with tempfile.TemporaryDirectory() as root:
            for i, (patch, code, state) in enumerate([
                ({}, 0, 'completed'), ({}, 2, 'unverified'),
                ({'anchors':[True, False, True]}, 1, 'anchor_miss'),
                ({'wer':'withhold'}, 0, 'unverified')]):
                directory = Path(root)/str(i)
                output = json.dumps(dict(metrics, **patch))
                command = [sys.executable, '-I', '-c', f'print({output!r});raise SystemExit({code})']
                supervise(directory, command, False)
                raw = (directory/'status.json').read_text()
                self.assertNotIn('withhold', raw)
                self.assertEqual(json.loads(raw)['state'], state)
                self.assertEqual(json.loads(raw)['exit_code'], code)
                with self.assertRaises(FileExistsError):
                    supervise(directory, command, False)
            directory = Path(root)/'timeout'
            supervise(directory, [sys.executable, '-I', '-c', 'import time;time.sleep(15)'], True, 0.05)
            self.assertEqual(json.loads((directory/'status.json').read_text())['state'],
                             'timeout_cleanup_unverified')


if __name__ == '__main__':
    unittest.main()
