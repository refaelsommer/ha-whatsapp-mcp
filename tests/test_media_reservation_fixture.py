import multiprocessing
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parent/'integration'))
from check_media_reservations import crash_probe


class ReservationFixtureTests(unittest.TestCase):
    def test_spawn_fixture_keeps_sync_objects_until_forced_death(self):
        with tempfile.TemporaryDirectory() as directory:
            allocated = crash_probe(Path(directory), multiprocessing.get_context('spawn'))
            self.assertGreaterEqual(allocated, 8*1024*1024)
            self.assertEqual(list(Path(directory).iterdir()), [])


if __name__ == '__main__': unittest.main()
