"""Owner audio archive revalidation uses one fresh account-local snapshot."""
from pathlib import Path
import sqlite3
import sys
from unittest import TestCase, main

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from named_archive import query


def seed(db):
    db.executescript("""
        CREATE TABLE messages(
            seq INTEGER PRIMARY KEY, chat_jid TEXT, message_id TEXT, text TEXT,
            from_me INTEGER, sender_jid TEXT, forwarded INTEGER DEFAULT 0,
            timestamp INTEGER, edited_at INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0,
            expires_at INTEGER DEFAULT 0, media_type TEXT DEFAULT '',
            UNIQUE(chat_jid, message_id)
        );
        INSERT INTO messages(chat_jid,message_id,text,from_me,timestamp,media_type) VALUES
            ('a','request','Assistant transcribe',1,200,''),
            ('a','clip','',0,100,'audio'),
            ('b','clip','',0,100,'document'),
            ('b','other','',0,100,'audio');
    """)


REQUEST = dict(operation='verify_voice_attachment', jid='a', message_id='request',
               kind='new', source_seconds=200, names=['Assistant'], attachment_id='clip')


class VoiceArchive(TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        seed(self.db)
        self.db.execute('BEGIN')

    def read(self, **changes):
        return query(self.db, dict(REQUEST, **changes))

    def test_matches_existing_owner_checks_and_source_options(self):
        for include in (False, True):
            result = self.read(include_source_text=include)
            source = self.read(operation='verify_invocation', include_source_text=include)
            self.assertTrue(source['verified'])
            self.assertEqual(result, dict(source, voice_attachment_kind='audio'))
            self.assertNotIn('voice_attachment_kind', source)
        self.db.execute("UPDATE messages SET edited_at=201 WHERE message_id='request'")
        self.assertTrue(self.read()['superseded'])
        self.assertEqual(self.read(kind='edit', source_seconds=201)['voice_attachment_kind'], 'audio')

    def test_reaction_direct_and_quoted(self):
        for message in ('clip', 'request'):
            result = self.read(kind='reaction', message_id=message)
            self.assertEqual(result['trigger_kind'], 'reaction')
            self.assertEqual(result['voice_attachment_kind'], 'audio')

    def test_missing_wrong_chat_and_invalid_ids(self):
        for target in ('missing', 'other', 'request'):
            self.assertEqual(self.read(attachment_id=target),
                             dict(verified=True, later_message=False, voice_attachment_kind=False))
        for target in (None, '', ' ', 5, ['clip'], 'c'*129, 'clip\n'):
            self.assertEqual(self.read(attachment_id=target), dict(verified=False, voice_attachment_kind=False))
        self.assertFalse(self.read(jid='b')['verified'])

    def test_deleted_expired_and_non_audio_attachment(self):
        for field in ('deleted', 'expires_at'):
            self.db.execute(f"UPDATE messages SET {field}=1 WHERE chat_jid='a' AND message_id='clip'")
            self.assertIs(self.read()['voice_attachment_kind'], False)
            self.db.execute(f"UPDATE messages SET {field}=0 WHERE chat_jid='a' AND message_id='clip'")
        self.db.execute("UPDATE messages SET media_type='image' WHERE message_id='clip'")
        self.assertEqual(self.read()['voice_attachment_kind'], 'image')

    def test_no_attachment_lookup_without_verified_owner(self):
        traces = []
        self.db.set_trace_callback(traces.append)
        for args in (dict(participant='member'), dict(participant=None),
                     dict(participant='member', kind='reaction'), dict(names=['missing']),
                     dict(source_seconds=100), dict(message_id='clip'), dict(message_id='missing')):
            self.assertFalse(self.read(**args)['verified'])
            self.assertIs(self.read(**args)['voice_attachment_kind'], False)
        for field in ('deleted', 'expires_at', 'forwarded'):
            self.db.execute(f"UPDATE messages SET {field}=1 WHERE message_id='request'")
            self.assertFalse(self.read()['verified'])
            self.assertIs(self.read()['voice_attachment_kind'], False)
            self.db.execute(f"UPDATE messages SET {field}=0 WHERE message_id='request'")
        self.assertFalse(any('SELECT media_type' in sql for sql in traces))


if __name__ == '__main__':
    main()
