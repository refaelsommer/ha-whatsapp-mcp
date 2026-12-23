"""SQLite worker-format regressions. No network, worker, or private archive."""
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

APP = Path('/app/single') if Path('/app/single/message_insights.py').exists() else Path(__file__).resolve().parents[2] / 'whatsapp_mcp'
sys.path.insert(0, str(APP))
from message_insights import MAX_INSIGHT_BYTES, MAX_MESSAGES, MAX_PEOPLE, enrich
from named_archive import query


CHAT = '111@g.us'
OTHER = '222@g.us'
PERSON = '123456789@lid'
YES = sha256('כן'.encode()).hexdigest()
NO = sha256('לא'.encode()).hexdigest()
# waE2E.PollCreationMessage wire fixture: encKey, name, two nested Options,
# selectableOptionsCount, ContextInfo, correctAnswer. Expose only the public fields.
POLL = (b'\x0a\x06secret\x12\x05Meet?\x1a\x06\x0a\x04' + 'כן'.encode() +
        b'\x1a\x06\x0a\x04' + 'לא'.encode() + b'\x20\x00\x2a\x04safe\x42\x06\x0a\x04quiz')


class Insights(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript("""
            PRAGMA trusted_schema=OFF;
            CREATE TABLE messages(chat_jid,message_id,from_me,media_type,media_ref,deleted DEFAULT 0,
                expires_at DEFAULT 0,seq INTEGER PRIMARY KEY,text,timestamp DEFAULT 1, sender_jid,
                UNIQUE(chat_jid,message_id));
            CREATE TABLE chats(jid TEXT PRIMARY KEY,name);
            CREATE TABLE receipts(chat_jid,message_id,participant_jid,delivered_at,read_at,played_at,
                PRIMARY KEY(chat_jid,message_id,participant_jid));
            CREATE TABLE poll_votes(chat_jid,poll_id,voter_jid,selected,voted_at DEFAULT 0,
                PRIMARY KEY(chat_jid,poll_id,voter_jid));
        """)
        self.db.execute("INSERT INTO chats VALUES(?,?)", (PERSON,'דנה'))

    def message(self, mid='a', *, outgoing=True, kind='poll', blob=POLL, chat=CHAT):
        self.db.execute('INSERT INTO messages(chat_jid,message_id,from_me,media_type,media_ref) VALUES(?,?,?,?,?)',
                        (chat,mid,outgoing,kind,blob))
        return dict(chat_jid=chat,id=mid)

    def vote(self, choice, who=PERSON, mid='a', chat=CHAT):
        self.db.execute('INSERT OR REPLACE INTO poll_votes(chat_jid,poll_id,voter_jid,selected) VALUES(?,?,?,?)',
                        (chat,mid,who,choice))

    def receipt(self, mid='a', who=PERSON, chat=CHAT):
        self.db.execute('INSERT INTO receipts VALUES(?,?,?,10,0,30)', (chat,mid,who))

    def test_observations_not_inferred_and_exact_message_chat_keys(self):
        group = self.message()
        other = self.message(chat=OTHER)
        self.receipt()
        self.vote(YES + ',' + NO)
        self.vote(NO,'4@lid',chat=OTHER)
        self.vote('a'*64,'3@lid')
        self.vote(YES,'2@lid')
        self.vote('','2@lid')
        enrich(self.db,[group,other],receipts=True,polls=True)
        self.assertEqual(group['read_receipts'],dict(coverage='observed_only',delivered_count=1,
                         read_count=0,played_count=1,participants=[dict(name='דנה',delivered_at=10,played_at=30)],
                         truncated=False))
        self.assertEqual(other['read_receipts']['participants'],[])
        self.assertEqual(group['poll_results'],dict(coverage='observed_only',question='Meet?',
                         multiple=True,anonymous=False,truncated=False,unknown_option_votes=1,
                         options=[dict(name='כן',votes=1,voters=['דנה']),dict(name='לא',votes=1,voters=['דנה'])]))
        self.assertEqual([o['votes'] for o in other['poll_results']['options']], [0,1])
        for secret in (PERSON,YES,NO,'secret','safe','quiz'):
            self.assertNotIn(secret,json.dumps(group))

    def test_anonymous_poll_and_sensitive_labels(self):
        row = self.message(blob=POLL.replace(b'\x20\x00',b'\x20\x01') + b'\x50\x01')
        self.vote(YES)
        self.receipt(who='3@lid')
        self.db.execute("INSERT INTO chats VALUES('3@lid','+972 123-4567')")
        enrich(self.db,[row],receipts=True,polls=True)
        result = row['poll_results']
        self.assertTrue(result['anonymous'])
        self.assertFalse(result['multiple'])
        self.assertEqual(result['options'],[dict(name='כן',votes=1),dict(name='לא',votes=0)])
        self.assertNotIn('דנה',str(row))
        self.assertNotIn('name',row['read_receipts']['participants'][0])

    def test_unsupported_archive_and_invalid_protobuf(self):
        rows = [self.message(str(i),blob=blob) for i,blob in enumerate(
            (None,b'',POLL[:-1],POLL+b'\x50\x01\x50\x00',POLL+b'\x80'*11,b'x'*40000,POLL+b'\x52\x00'))]
        self.db.execute('DROP TABLE receipts')
        enrich(self.db,rows,receipts=True,polls=True)
        for row in rows:
            for key in ('read_receipts','poll_results'):
                self.assertEqual(row[key],dict(coverage='unavailable'))
        row = self.message()
        self.db.execute('DROP TABLE poll_votes')
        enrich(self.db,[row],polls=True)
        self.assertEqual(row['poll_results'],dict(coverage='unavailable'))

    def test_visibility_directions_and_options(self):
        rows = [self.message(mid) for mid in ('deleted','expired','default')]
        for row in rows:
            self.receipt(row['id'])
            self.vote(YES,mid=row['id'])
        self.db.execute("UPDATE messages SET deleted=1 WHERE message_id='deleted'")
        self.db.execute("UPDATE messages SET expires_at=1 WHERE message_id='expired'")
        enrich(self.db,rows[:2],receipts=True,polls=True)
        enrich(self.db,rows)
        self.assertTrue(all(set(row)=={'chat_jid','id'} for row in rows))
        incoming = self.message('incoming',outgoing=False)
        self.receipt('incoming')
        plain = self.message('plain',kind='')
        enrich(self.db,[incoming,plain],receipts=True,polls=True)
        self.assertNotIn('read_receipts',incoming)
        self.assertIn('poll_results',incoming)
        self.assertNotIn('poll_results',plain)
        self.assertIn('read_receipts',plain)

    def test_corrupt_evidence_does_not_turn_into_zero_or_poison_another_row(self):
        bad, good = self.message(), self.message('b')
        self.vote('not-a-digest')
        self.vote(NO,mid='b')
        self.receipt()
        self.receipt('b')
        self.db.execute("UPDATE receipts SET played_at=-1 WHERE message_id='a'")
        enrich(self.db,[bad,good],polls=True,receipts=True)
        for field in ('poll_results','read_receipts'):
            self.assertEqual(bad[field],dict(coverage='unavailable'))
            self.assertEqual(good[field]['coverage'],'observed_only')

    def test_independent_count_limit_and_bounded_observations(self):
        row = self.message()
        for i in range(MAX_PEOPLE+1):
            self.receipt(who=f'{i}@lid')
        self.db.execute('UPDATE receipts SET delivered_at=0,read_at=20')
        self.vote(YES)
        enrich(self.db,[row],receipts=True)
        result = row['read_receipts']
        self.assertTrue(result['truncated'])
        self.assertEqual(len(result['participants']),MAX_PEOPLE)
        self.assertEqual(result['read_count'],MAX_PEOPLE+1)
        self.assertEqual(result['delivered_count'],0)
        with patch('message_insights.MAX_OBSERVATIONS',1):
            enrich(self.db,[row],receipts=True,polls=True)
        self.assertEqual(row['read_receipts'],dict(coverage='unavailable'))
        self.assertEqual(row['poll_results']['options'][0]['votes'],1)

    def test_one_batch_caps_names_counts_and_page_bytes(self):
        rows = [self.message(str(i)) for i in range(MAX_MESSAGES)]
        for i in range(MAX_PEOPLE+2):
            who = f'{i}@lid'
            self.db.execute('INSERT INTO chats VALUES(?,?)',(who,'א'*60))
            for row in rows:
                self.vote(YES,who,mid=row['id'])
        queries = []
        self.db.set_trace_callback(queries.append)
        enrich(self.db,rows,polls=True)
        self.assertEqual(sum(q.startswith('WITH wanted') for q in queries),2)
        self.assertLess(len(json.dumps(rows)),MAX_INSIGHT_BYTES)
        result = rows[0]['poll_results']
        self.assertEqual(result['options'][0]['votes'],MAX_PEOPLE+2)
        self.assertEqual(len(result['options'][0]['voters']),MAX_PEOPLE)
        self.assertTrue(result['truncated'])
        self.assertEqual(rows[-1]['poll_results'],dict(coverage='unavailable',truncated=True))

    def test_reader_hides_lookahead_and_internal_chat_key(self):
        self.message('b')
        self.message()
        self.vote(YES)
        self.receipt()
        self.db.execute('PRAGMA query_only=ON')
        rows = query(self.db,dict(operation='list_messages',jid=CHAT,paged=True,since=0,until=2,limit=2,
                                  include_read_receipts=True,include_poll_results=True))
        self.assertEqual(rows[0]['message_id'],'a')
        self.assertNotIn('chat_jid',rows[0])
        self.assertEqual(rows[0]['poll_results']['options'][0]['votes'],1)
        self.assertEqual(rows[0]['read_receipts']['delivered_count'],1)
        self.assertNotIn('poll_results',rows[1])
        self.assertNotIn('read_receipts',rows[1])


if __name__ == '__main__':
    unittest.main()
