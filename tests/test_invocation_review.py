from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
from invocation_queue import InvocationQueue,InvocationQueueError


class InvocationReviewTests(unittest.TestCase):
    def fixture(self,account='person-a',batch_id=None):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        root=Path(temp.name)/'queue';q=InvocationQueue(root,account,initialize=True);self.addCleanup(q.close)
        chat='31600000001@s.whatsapp.net';q.accept(chat);batch=q.claim(batch_id=batch_id);q.finish(batch.id,'unknown')
        return q,root,batch,chat

    def test_both_accounts_review_preserves_later_arrivals(self):
        for account in ('person-a','person-b'):
            with self.subTest(account=account):
                q,root,batch,chat=self.fixture(account);q.accept(chat)
                review=q.review_snapshot(batch.id)
                self.assertEqual(review['chats_with_new_arrivals'],1)
                self.assertNotIn(chat,str(review))
                q.resolve_unknown(batch.id,'delivered',evidence_digest='a'*64,expected_snapshot=review['snapshot'])
                later=q.claim();self.assertEqual(later.chats,(chat,));self.assertNotEqual(later.id,batch.id)
                q.finish(later.id,'delivered')
                q.resolve_unknown(batch.id,'delivered',evidence_digest='a'*64,expected_snapshot=review['snapshot'])
                self.assertIsNone(q.claim());self.assertEqual(q.counts(),{'delivered':1})

    def test_confirmed_delivery_without_new_events_does_not_replay(self):
        q,root,batch,chat=self.fixture();review=q.review_snapshot(batch.id)
        q.resolve_unknown(batch.id,'delivered',evidence_digest='a'*64,expected_snapshot=review['snapshot'])
        self.assertIsNone(q.claim())
        with self.assertRaises(InvocationQueueError):q.finish(batch.id,'not_sent')
        with self.assertRaises(InvocationQueueError):q.resolve_unknown(batch.id,'not_sent',evidence_digest='a'*64,expected_snapshot=review['snapshot'])

    def test_confirmed_not_sent_becomes_pending_under_new_batch(self):
        q,root,batch,chat=self.fixture();review=q.review_snapshot(batch.id)
        q.resolve_unknown(batch.id,'not_sent',evidence_digest='b'*64,expected_snapshot=review['snapshot'])
        later=q.claim();self.assertNotEqual(later.id,batch.id);self.assertEqual(later.chats,(chat,))
        with self.assertRaises(InvocationQueueError):q.finish(batch.id,'delivered')

    def test_stale_snapshot_cannot_apply_after_new_arrival(self):
        q,root,batch,chat=self.fixture();review=q.review_snapshot(batch.id);q.accept(chat)
        with self.assertRaises(InvocationQueueError):q.resolve_unknown(batch.id,'not_sent',evidence_digest='a'*64,expected_snapshot=review['snapshot'])
        self.assertEqual(q.counts(),{'unknown':1});self.assertIsNone(q.claim())

    def test_missing_wrong_and_conflicting_evidence_are_rejected(self):
        q,root,batch,chat=self.fixture();review=q.review_snapshot(batch.id)
        for evidence,snapshot in (('',review['snapshot']),('a'*64,'0'*64),(True,review['snapshot'])):
            with self.assertRaises(InvocationQueueError):q.resolve_unknown(batch.id,'delivered',evidence_digest=evidence,expected_snapshot=snapshot)
        with self.assertRaises(InvocationQueueError):q.review_snapshot('unknown_batch')
        q.resolve_unknown(batch.id,'delivered',evidence_digest='a'*64,expected_snapshot=review['snapshot'])
        with self.assertRaises(InvocationQueueError):q.resolve_unknown(batch.id,'delivered',evidence_digest='b'*64,expected_snapshot=review['snapshot'])

    def test_additive_migration_and_reopen_preserve_recorded_review(self):
        q,root,batch,chat=self.fixture()
        with q.db:q.db.execute('DROP TABLE reviews')
        q.close();q=InvocationQueue(root,'person-a');self.addCleanup(q.close)
        self.assertEqual(q.counts(),{'unknown':1})
        review=q.review_snapshot(batch.id)
        q.resolve_unknown(batch.id,'not_sent',evidence_digest='c'*64,expected_snapshot=review['snapshot'])
        q.close();q=InvocationQueue(root,'person-a');self.addCleanup(q.close)
        q.resolve_unknown(batch.id,'not_sent',evidence_digest='c'*64,expected_snapshot=review['snapshot'])
        self.assertEqual(q.counts(),{'pending':1})
        self.assertEqual(q.db.execute('SELECT COUNT(*) FROM reviews').fetchone()[0],1)

    def test_other_account_batch_cannot_be_reviewed(self):
        a,_,batch,_=self.fixture('person-a');b,_,_,_=self.fixture('person-b')
        snapshot=a.review_snapshot(batch.id)['snapshot']
        with self.assertRaises(InvocationQueueError):b.resolve_unknown(batch.id,'delivered',evidence_digest='a'*64,expected_snapshot=snapshot)

    def test_bounded_read_only_review_inventory(self):
        q,root,first,chat=self.fixture()
        q.accept('2@s.whatsapp.net');second=q.claim();q.finish(second.id,'unknown')
        q.accept('3@s.whatsapp.net')
        before=q.counts()
        page=q.unknown_batches(limit=1)
        self.assertEqual(len(page['batches']),1);self.assertIsNotNone(page['next_cursor'])
        following=q.unknown_batches(limit=1,after=page['next_cursor'])
        self.assertEqual(len(following['batches']),1);self.assertIsNone(following['next_cursor'])
        self.assertEqual({page['batches'][0]['batch'],following['batches'][0]['batch']},{first.id,second.id})
        self.assertNotIn('@s.whatsapp.net',str(page)+str(following))
        self.assertEqual(q.counts(),before)
        for limit in (True,0,101):
            with self.assertRaises(InvocationQueueError):q.unknown_batches(limit=limit)

    def test_same_batch_identifier_cannot_reuse_another_account_snapshot(self):
        a,_,first,_=self.fixture('person-a','invoke_shared_fixture')
        b,_,second,_=self.fixture('person-b','invoke_shared_fixture')
        left=a.review_snapshot(first.id)['snapshot'];right=b.review_snapshot(second.id)['snapshot']
        self.assertNotEqual(left,right)
        with self.assertRaises(InvocationQueueError):
            b.resolve_unknown(second.id,'delivered',evidence_digest='a'*64,expected_snapshot=left)
        self.assertEqual(b.counts(),{'unknown':1})
