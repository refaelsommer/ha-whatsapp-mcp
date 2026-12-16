"""Synthetic account archive activity tests, including the production CLI."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

APP = Path(__file__).resolve().parents[2] / 'whatsapp_mcp'
sys.path.insert(0, str(APP))
from named_archive import query


class Activity(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cwd = folder.name
        self.db = sqlite3.connect(Path(self.cwd) / 'whatsapp.db')
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE messages(chat_jid,from_me,timestamp,media_type,text,deleted,expires_at);
            CREATE TABLE chats(jid PRIMARY KEY,name);
            INSERT INTO chats VALUES ('1@g.us','Study Group');
            INSERT INTO messages VALUES
              ('1@g.us',0,100,'image','HTTPS://example.test http://example.test',0,0),
              ('1@g.us',1,199,'audio','private',0,0),
              ('1@g.us',1,99,'video','private',0,0),
              ('1@g.us',1,200,'video','private',0,0),
              ('1@g.us',0,160,'image','private',1,0),
              ('1@g.us',0,170,'image','private',0,60),
              ('2@lid',0,120,'video',NULL,0,0),
              ('3@s.whatsapp.net',1,170,'document','www.example.test',0,0),
              ('4@g.us',1,150,'audio','private',0,0),
              ('5@newsletter',0,150,'image','private',0,0),
              ('status@broadcast',0,130,'video','private',0,0);
        """)
        self.db.executescript('ALTER TABLE messages ADD COLUMN seq INTEGER; UPDATE messages SET seq=rowid;')
        self.args = dict(operation='list_active_chats', since=100, until=200, limit=10,
                         permitted_jids=['1@g.us','1@g.us','2@lid','3@s.whatsapp.net',
                                         '5@newsletter','status@broadcast'])

    def test_scope_window_and_direction(self):
        rows = query(self.db, dict(self.args, direction='received'))
        self.assertEqual([r['chat_jid'] for r in rows], ['1@g.us','2@lid'])
        self.assertEqual(rows[0], dict(chat_jid='1@g.us', display_name='Study Group', kind='group',
            messages_received=1, messages_sent=1, owner_wrote=True, first_message_ts=100,
            last_message_ts=199, participant_count=None, archived=None, muted=None, limited=False,
            media_counts=dict(image=1,audio=1,video=0,document=0,link=1)))
        self.assertFalse(rows[1]['owner_wrote'])
        self.assertEqual(rows[1]['media_counts']['video'], 1)
        self.assertEqual(query(self.db, dict(self.args, permitted_jids=[])), [])

    def test_legacy_limit_applies_before_time_and_direction(self):
        args = dict(self.args, scan_limit=1, include_direct=False)
        self.assertEqual(query(self.db, args), [])
        args['scan_limit'] = 2
        row, = query(self.db, args)
        self.assertTrue(row['limited'])
        self.assertEqual(row['messages_sent'], 1)
        self.assertEqual(row['messages_received'], 0)
        self.assertEqual(query(self.db, dict(args, direction='received')), [])
        with self.assertRaises(ValueError):
            query(self.db, dict(args, scan_limit=-1))

    def test_local_chat_flags_are_current_even_for_old_window(self):
        self.db.create_function('unixepoch', 0, lambda: 500)
        self.db.execute('ALTER TABLE chats ADD COLUMN archived INTEGER')
        self.db.execute('UPDATE chats SET archived=1')
        group, direct, _ = query(self.db, self.args)
        self.assertIs(group['archived'], True)
        self.assertIsNone(group['muted'])
        self.assertIsNone(direct['archived'])
        self.db.execute('ALTER TABLE chats ADD COLUMN muted_until INTEGER')
        for until, expected in ((-1,True),(0,False),(500,False),(501,True),(None,None),(-2,None)):
            with self.subTest(until=until):
                self.db.execute('UPDATE chats SET archived=0, muted_until=?', (until,))
                group, direct, _ = query(self.db, self.args)
                self.assertIs(group['archived'], False)
                self.assertIs(group['muted'], expected)
                self.assertIsNone(group['participant_count'])
                self.assertIsNone(direct['muted'])

    def test_kind_cursor(self):
        page = query(self.db, dict(self.args, limit=1, include_groups=False))
        self.assertEqual(page[0]['chat_jid'], '2@lid')
        rest = query(self.db, dict(self.args, after=page[0]['chat_jid'], direction='sent'))
        self.assertEqual([r['chat_jid'] for r in rest], ['3@s.whatsapp.net'])
        self.assertEqual(rest[0]['media_counts']['document'], 1)
        self.assertEqual(rest[0]['media_counts']['link'], 1)
        groups = query(self.db, dict(self.args, include_direct=False))
        self.assertEqual([r['chat_jid'] for r in groups], ['1@g.us'])

    def test_read_only_cli_large_scope(self):
        self.args['permitted_jids'].extend(f'{j}@lid' for j in range(1000, 3000))
        result = subprocess.run([sys.executable, '-I', str(APP/'named_archive.py')],
                                cwd=self.cwd, input=json.dumps(self.args), capture_output=True,
                                text=True, check=True, timeout=10)
        self.assertEqual(len(json.loads(result.stdout)), 3)
        self.assertNotIn('private', result.stdout)
        self.assertNotIn('example.test', result.stdout)


if __name__ == '__main__':
    unittest.main()
