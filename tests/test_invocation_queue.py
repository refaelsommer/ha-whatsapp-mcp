from pathlib import Path
import os
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
from invocation_queue import InvocationQueue,InvocationQueueError


class InvocationQueueTests(unittest.TestCase):
    def fixture(self,account='person-a',**kwargs):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        root=Path(temp.name)/'queue'
        queue=InvocationQueue(root,account,initialize=True,**kwargs);self.addCleanup(queue.close)
        return queue,root

    def test_both_accounts_coalesce_and_preserve_arrivals_during_delivery(self):
        for account in ('person-a','person-b'):
            with self.subTest(account=account):
                q,root=self.fixture(account)
                q.accept('31600000001@s.whatsapp.net');q.accept('31600000001@s.whatsapp.net')
                first=q.claim();self.assertEqual(len(first.chats),1)
                self.assertIsNone(q.claim())
                q.accept(first.chats[0]);q.finish(first.id,'delivered');q.finish(first.id,'delivered')
                second=q.claim();self.assertNotEqual(first.id,second.id)
                q.finish(second.id,'delivered');self.assertIsNone(q.claim())
                self.assertEqual(q.counts(),{'delivered':1})
                self.assertNotIn(first.chats[0],repr(first))

    def test_restart_retains_pending_and_quarantines_claimed(self):
        q,root=self.fixture()
        q.accept('31600000001@s.whatsapp.net');claimed=q.claim()
        q.accept('31600000002@s.whatsapp.net');q.close()
        q=InvocationQueue(root,'person-a');self.addCleanup(q.close)
        self.assertEqual(q.counts(),{'pending':1,'unknown':1})
        self.assertEqual(q.claim().chats,('31600000002@s.whatsapp.net',))
        with self.assertRaises(InvocationQueueError):q.finish(claimed.id,'not_sent')

    def test_unknown_delivery_does_not_replay_on_new_signal(self):
        q,_=self.fixture();chat='31600000001@s.whatsapp.net';q.accept(chat)
        batch=q.claim();q.finish(batch.id,'unknown');q.accept(chat)
        self.assertIsNone(q.claim());self.assertEqual(q.counts(),{'unknown':1})
        with self.assertRaises(InvocationQueueError):q.finish(batch.id,'delivered')

    def test_known_no_dispatch_can_be_retried_without_losing_events(self):
        q,_=self.fixture();q.accept('31600000001@s.whatsapp.net')
        first=q.claim();q.finish(first.id,'not_sent');second=q.claim()
        self.assertNotEqual(first.id,second.id);self.assertEqual(first.chats,second.chats)
        with self.assertRaises(InvocationQueueError):q.finish(first.id,'delivered')

    def test_batch_limit_and_capacity_are_bounded(self):
        q,_=self.fixture(capacity=2,batch_capacity=1)
        q.accept('1@s.whatsapp.net');q.accept('2@s.whatsapp.net')
        with self.assertRaises(InvocationQueueError):q.accept('3@s.whatsapp.net')
        batch=q.claim(1);self.assertEqual(len(batch.chats),1);q.finish(batch.id,'delivered')
        with self.assertRaises(InvocationQueueError):q.claim()

    def test_private_owner_account_and_no_implicit_initialization(self):
        q,root=self.fixture()
        with self.assertRaises(InvocationQueueError):InvocationQueue(root,'person-a')
        q.close()
        with self.assertRaises(InvocationQueueError):InvocationQueue(root,'person-b')
        with self.assertRaises(InvocationQueueError):InvocationQueue(root/'missing','person-a')
        (root/'invocations.sqlite3').chmod(0o644)
        with self.assertRaises(InvocationQueueError):InvocationQueue(root,'person-a')

    def test_invalid_inputs_do_not_enqueue(self):
        q,_=self.fixture()
        for value in ('message text','AUTO_ABC','1@other',None):
            with self.assertRaises(InvocationQueueError):q.accept(value)
        for limit in (True,0,201):
            with self.assertRaises(InvocationQueueError):q.claim(limit)
        self.assertEqual(q.counts(),{})

    def test_abrupt_process_exit_retains_unknown_claim(self):
        import subprocess
        q,root=self.fixture();q.close()
        program='from invocation_queue import InvocationQueue; import os,sys; q=InvocationQueue(sys.argv[1],"person-a"); q.accept("1@s.whatsapp.net"); q.claim(); os._exit(17)'
        env=dict(os.environ,PYTHONPATH=str(Path(__file__).parents[1]/'candidates'))
        result=subprocess.run([sys.executable,'-c',program,str(root)],env=env,timeout=5)
        self.assertEqual(result.returncode,17)
        reopened=InvocationQueue(root,'person-a');self.addCleanup(reopened.close)
        self.assertEqual(reopened.counts(),{'unknown':1});self.assertIsNone(reopened.claim())

    def test_unsafe_database_shapes_are_rejected(self):
        for mode in ('symlink','hardlink','fifo'):
            with self.subTest(mode=mode):
                q,root=self.fixture();q.close();database=root/'invocations.sqlite3'
                if mode=='symlink':
                    database.rename(root/'target');database.symlink_to(root/'target')
                elif mode=='hardlink':os.link(database,root/'linked')
                else:database.unlink();os.mkfifo(database,0o600)
                with self.assertRaises(InvocationQueueError):InvocationQueue(root,'person-a')

    def test_persisted_invalid_chat_is_not_replayed(self):
        q,_=self.fixture()
        with q.db:q.db.execute("INSERT INTO chats VALUES ('private arbitrary value',1,'pending',NULL)")
        with self.assertRaises(InvocationQueueError):q.claim()

    def test_trusted_batch_identity_is_durable_and_never_reused(self):
        q,_=self.fixture();q.accept('1@s.whatsapp.net')
        batch=q.claim(batch_id='invoke_fixture')
        self.assertEqual(batch.id,'invoke_fixture');q.finish(batch.id,'not_sent')
        with self.assertRaises(InvocationQueueError):q.claim(batch_id='invoke_fixture')
        with self.assertRaises(InvocationQueueError):q.accept('1'*250+'@s.whatsapp.net')
