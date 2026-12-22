"""Synthetic SQL dialect and parameter binding checks over an isolated relation."""
from pathlib import Path
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from search_sql import parse_sql, search_fold


class SearchDialect(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.create_function('search_fold', 1, search_fold)
        self.db.execute('CREATE TABLE messages(id,text,timestamp,day,from_me,media_type,chat_jid,sender_jid)')
        self.db.executemany('INSERT INTO messages VALUES(?,?,?,?,?,?,?,?)', [
            ('a', "ג'יין נפגשת", 3600, '1970-01-01', 1, '', 'a@g.us', 'owner'),
            ('b', 'שָׁלוֹם ל\u200fכולם', 86400, '1970-01-02', 0, 'image', 'b@g.us', 'member'),
            ('c', 'Sample', 86401, '1970-01-02', 0, '', 'a@g.us', 'member'),
        ])

    def ids(self, where):
        plan = parse_sql('SELECT id, text FROM messages WHERE ' + where + ' ORDER BY timestamp DESC LIMIT 3;')
        self.assertEqual(plan['columns'], ['id', 'text'])
        self.assertEqual(plan['limit'], 3)
        return [r[0] for r in self.db.execute('SELECT id FROM messages WHERE ' + plan['where']
                                             + ' ORDER BY timestamp DESC', plan['params'])]

    def test_hebrew(self):
        self.assertEqual(self.ids("text LIKE '%שלום%'"), ['b'])
        self.assertEqual(self.ids("text LIKE '%לכ_לם'"), ['b'])
        self.assertEqual(self.ids("text = 'שָׁלוֹם לכולם'"), ['b'])
        self.assertEqual(self.ids("text LIKE '%SAmplE%'"), ['c'])
        self.assertEqual(self.ids("text LIKE '" + '%' * 32 + "Sample'"), ['c'])

    def test_conditions(self):
        self.assertEqual(self.ids("text LIKE 'ג''יין%' AND chat_jid='a@g.us'"), ['a'])
        self.assertEqual(self.ids("text NOT LIKE 'שלום%' and NOT from_me=true"), ['c'])
        self.assertEqual(self.ids("text='SAMPLE' OR media_type='image' AND from_me=1"), ['c'])
        self.assertEqual(self.ids("(text='SAMPLE' OR media_type='image') AND from_me=1"), [])
        self.assertEqual(self.ids("timestamp >= '1970-01-01T03:00:00+02:00' AND timestamp < 86401"), ['b','a'])
        self.assertEqual(self.ids("day >= '1970-01-02' AND sender_jid = 'member' AND id <> 'c'"), ['b'])
        self.assertEqual(self.ids("text = 'x'' OR 1=1 --'"), [])
        self.assertEqual(self.ids("NOT (from_me=false OR id!='a')"), ['a'])

    def test_projection(self):
        self.assertEqual(parse_sql('select * from messages'),
                         dict(where='1', params=[], group=None, columns=['*'], limit=None))
        self.assertEqual(parse_sql('select count(*) from messages')['columns'], ['count'])
        for key in ('chat_jid', 'sender_jid', 'day'):
            plan = parse_sql(f'SELECT {key},COUNT(*) FROM messages GROUP BY {key}')
            self.assertEqual(plan['group'], key)
            self.assertEqual(plan['columns'], [key, 'count'])

    def test_rejections_and_no_reflection(self):
        for bad in [None, '', 'SELECT * FROM sqlite_master', 'pragma database_list', 'SELECT random() FROM messages',
                    'select id,id from messages', 'SELECT text,count(*) from messages group by text',
                    'select chat_jid,count(*) from messages', 'select * from messages group by day',
                    'select * from messages -- comment', 'select * from messages; delete from messages',
                    'select * from messages limit 501', 'select * from messages limit 0',
                    'select * from messages order by timestamp asc', 'select * from messages offset 5',
                    'select * from messages where ' + 'NOT ' * 9 + "text='private'",
                    'select * from messages where ' + ' OR '.join(['from_me=1'] * 25),
                    *['select * from messages where ' + expr for expr in [
                        "text like 'private", "text = 'private' /* comment */", "id = 'private' union select 1",
                        "text=private", "id='private' or 1=1", "chat_jid like '%'", "day='2026-02-29'",
                        "timestamp='2026-01-01'", "timestamp='1970-01-01T00:00:00+00:60'",
                        "text='" + 'a'*4096 + "'", "text='\x00'", "text='\ud800'", "from_me=2",
                        "text LIKE '%\u05b0%'", "text LIKE '%\u200f%'", "text NOT LIKE '%__%'",
                        "text='\u05bc'", "text LIKE '" + '%' * 32 + "Sample_'",
                        "text = ?1", 'timestamp>99999999999999999999999', 'not', "((id='a')",
                    ]]]:
            with self.subTest(sql=bad), self.assertRaises(ValueError) as error:
                parse_sql(bad)
            self.assertNotIn('private', str(error.exception))


if __name__ == '__main__':
    unittest.main()
