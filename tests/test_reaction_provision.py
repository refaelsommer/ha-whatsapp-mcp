"""Reaction activation must not inherit or infer cloud read permission."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('reaction_provision', Path(__file__).parents[1] / 'candidates/reactions/reaction_provision.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ReactionProvisionTests(unittest.TestCase):
    def test_only_explicit_option_and_ready_cloud_enable_registration(self):
        for option in (None, False, True, 'true', 1):
            for ready in (False, True, 'true', 1):
                with self.subTest(option=option, ready=ready):
                    options = {} if option is None else {'cloud_reaction_read_enabled': option}
                    before = options.copy()
                    env = {'HA_DOT_REACTION_READ': 'true', 'UNRELATED': 'preserved'}
                    expected = option is True and ready is True
                    self.assertEqual(module.configure_reactions(options, ready, env), expected)
                    self.assertEqual(env, {'HA_DOT_REACTION_READ': 'true' if expected else 'false', 'UNRELATED': 'preserved'})
                    self.assertEqual(options, before)


if __name__ == '__main__':
    unittest.main()
