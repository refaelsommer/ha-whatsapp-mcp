"""Attachment routing cannot broaden or change an existing archive or invocation grant."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from worker_policy import attachment_policy


class AttachmentPolicy(unittest.TestCase):
    def setUp(self):
        self.source = dict(tool='list_messages', starts_at='start', expires_at='end',
                           argument_scope='constrained', arguments=dict(chat_jid=['one','two'],limit=[5]))
        self.profile = dict(policy=json.dumps(dict(grants=[self.source])))

    def test_explicit_subset_and_original_fingerprint(self):
        self.assertEqual(attachment_policy(self.profile), self.profile['policy'])
        grants = json.loads(attachment_policy(dict(self.profile, attachment_chats=['two'])))['grants']
        self.assertEqual(grants, [self.source, dict(self.source,tool='get_media',arguments=dict(chat_jid=['two']))])
        self.assertEqual(json.loads(self.profile['policy'])['grants'], [self.source])

    def test_outside_scope_or_unknown_constraints(self):
        with self.assertRaises(ValueError):
            attachment_policy(dict(self.profile, attachment_chats=['foreign']))
        self.source['arguments']['after'] = ['boundary']
        with self.assertRaises(ValueError):
            attachment_policy(dict(policy=json.dumps(dict(grants=[self.source])), attachment_chats=['one']))


if __name__ == '__main__':
    unittest.main()
