import base64
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from media_transfer_budget import estimate


class TransferBudgetTests(unittest.TestCase):
    def test_large_file_requires_measured_throughput(self):
        result = estimate(2_000_000_000, 1)
        self.assertEqual(result['chunk_calls'], 7630)
        self.assertFalse(result['fits_assumed_budget'])
        self.assertLess(result['maximum_average_seconds_per_chunk'], .433)
        self.assertFalse(result['live_transfer_verified'])
        self.assertFalse(result['execution_authorized'])
        self.assertTrue(estimate(2_000_000_000, 10, 86400, 3600)['fits_assumed_budget'])

    def test_padding_matches_independently_encoded_chunks(self):
        for size in (1, 35, 262143, 262144, 262145, 524288):
            data = bytes(size)
            actual = sum(len(base64.b64encode(data[i:i+262144])) for i in range(0, size, 262144))
            self.assertEqual(estimate(size, 1)['base64_characters'], actual)

    def test_exact_expiry_is_not_success(self):
        self.assertFalse(estimate(35, 10, 20, 10)['fits_assumed_budget'])
        self.assertTrue(estimate(35, 9, 20, 10)['fits_assumed_budget'])

    def test_invalid_and_nonfinite_inputs(self):
        for args in ((True, 1), (0, 1), (2_000_000_001, 1), (1, True),
                     (1, float('nan')), (1, float('inf')), (1, 0),
                     (1, 1, 86401), (1, 1, 10, 10), (1, 1, 10, -1)):
            with self.assertRaises(ValueError):
                estimate(*args)
