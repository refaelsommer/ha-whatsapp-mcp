"""Owner request permissions across real reservations, synthetic archive and worker."""
import time
from threading import RLock
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import check_owner_request_guard as guard
from account_inventory import stamp
import chat_permissions
from cloud_catalog import CloudCatalog
from owner_requests import OwnerRequests, settings, set_permission, DELIVERY_GRACE_SECONDS


class Requests(unittest.TestCase):
    fixture = guard.OwnerRequestGuard.fixture

    def setup_account(self, paired=True, bot='grok'):
        self.fixture(paired=paired, bot=bot)
        self.ref = ref = next(iter(self.catalog.local_generations))
        self.catalog.accounts = self.accounts = self.registry
        self.base = dict(self.args, account_ref=ref, generation_stamp=stamp(ref,'gen'))
        worker = SimpleNamespace(token='local', standing_text_key='aa'*32, process=SimpleNamespace(poll=lambda:None))
        workers = SimpleNamespace(storage=self.accounts.root, account_locks={ref:RLock()}, running={ref:worker})
        self.api = self.catalog.owner_requests = OwnerRequests(self.catalog, workers, self.catalog.owner_requests.profiles)
        chat_permissions.set_account_role(self.accounts, ref, 'gen', 'write')
        self.other = '928@g.us'
        self.now = int(time.time())
        for key, target in [('archive','archive_client.query'),('send','codex_sends.WorkerTextClient.request')]:
            mock = patch(target)
            setattr(self,key,mock.start())
            self.addCleanup(mock.stop)
        self.archive.return_value = [self.other]
        self.receipt(self.other)

    def receipt(self,jid):
        self.send.return_value = dict(isError=False,structuredContent=dict(from_me=True,id='ack',chat_jid=jid))

    def switch(self,key,enabled=True):
        set_permission(self.accounts,self.ref,'gen',key,enabled,expected=not enabled)

    def call(self,op,**fields):
        result = CloudCatalog.call_tool(self.catalog,'owner_chat_request',dict(self.base,operation=op,**fields))
        return result['structuredContent']

    def resolve(self):
        return self.call('resolve',name='Example',chat_type='group')

    def schedule(self,**fields):
        return self.call('schedule',send_at=self.now+60,text='Reminder',**fields)

    def due(self,state='confirmed',late=0):
        with self.db:
            self.db.execute('UPDATE invocation_delivery SET state=?,receipt=?',(state,'original'))
        with patch('owner_requests.time.time',return_value=self.now+60+late):
            self.api.tick()
            self.api.tick()

    def test_defaults_and_independence(self):
        self.setup_account()
        self.assertEqual(settings(self.db,self.ref,'gen'),dict(cross_chat=False,schedule=False,image_reply=False))
        self.assertEqual(self.resolve()['error_code'],'OWNER_REQUEST_DISABLED')
        self.archive.assert_not_called()
        self.assertEqual(self.schedule()['error_code'],'OWNER_REQUEST_DISABLED')
        self.switch('cross_chat')
        alias = self.resolve()['alias']
        self.assertEqual(self.schedule(alias=alias)['error_code'],'OWNER_REQUEST_DISABLED')
        self.assertEqual(self.call('read',alias=alias,limit=0)['error_code'],'INVALID_ARGUMENT')
        self.archive.return_value = [dict(text='שלום')]
        self.assertEqual(self.call('read',alias=alias,limit=1)['messages'],[dict(text='שלום')])
        for _ in range(2):
            self.assertEqual(self.call('send',alias=alias,text='hello')['state'],'sent')
        self.send.assert_called_once()
        second = self.accounts.add('New','second')
        self.assertFalse(any(settings(self.db,second,'second').values()))
        with self.assertRaises(ValueError):
            self.switch('cross_chat')
        self.switch('cross_chat',False)
        self.assertEqual(self.call('read',alias=alias,limit=1)['error_code'],'OWNER_REQUEST_DISABLED')

    def test_same_chat_schedule_and_restart(self):
        self.setup_account(False,'dot')
        self.switch('schedule')
        self.receipt(self.base['chat_jid'])
        self.assertEqual(self.schedule()['state'],'scheduled')
        self.api.recover()
        self.due('preparing')
        self.send.assert_not_called()
        self.due()
        self.send.assert_called_once()
        self.assertEqual(self.db.execute('SELECT state,body,receipt FROM owner_request_jobs').fetchone(),('sent',None,'ack'))

    def test_both_switches(self):
        self.setup_account()
        self.switch('cross_chat')
        alias = self.resolve()['alias']
        self.switch('schedule')
        self.assertEqual(self.schedule(alias=alias)['state'],'scheduled')
        self.switch('image_reply')
        self.switch('image_reply',False)
        self.assertEqual(self.db.execute('SELECT state FROM owner_request_jobs').fetchone(),('scheduled',))
        self.switch('cross_chat',False)
        self.switch('cross_chat')
        self.due()
        self.send.assert_not_called()
        self.assertEqual(self.db.execute('SELECT state,body FROM owner_request_jobs').fetchone(),('cancelled',None))

    def test_cancel(self):
        self.setup_account()
        self.switch('schedule')
        job = self.schedule()['job_id']
        self.assertEqual(self.call('status',job_id=job)['state'],'scheduled')
        self.assertEqual(self.call('cancel',job_id=job)['state'],'cancelled')
        self.due()
        self.send.assert_not_called()

    def test_revoked(self):
        self.setup_account()
        self.switch('schedule')
        self.assertEqual(self.schedule()['state'],'scheduled')
        chat_permissions.set_account_role(self.accounts,self.ref,'gen','read')
        self.due()
        self.send.assert_not_called()

    def test_cross_schedule(self):
        self.setup_account()
        self.switch('schedule')
        self.switch('cross_chat')
        self.assertEqual(self.schedule(alias=self.resolve()['alias'])['state'],'scheduled')
        self.due()
        self.send.assert_called_once()

    def test_stopped(self):
        self.setup_account()
        self.switch('schedule')
        self.assertEqual(self.schedule()['state'],'scheduled')
        self.due('cancelled')
        self.send.assert_not_called()

    def test_expired(self):
        self.setup_account()
        self.switch('schedule')
        self.assertEqual(self.schedule()['state'],'scheduled')
        self.due(late=DELIVERY_GRACE_SECONDS+1)
        self.send.assert_not_called()

    def test_uncertain(self):
        self.setup_account()
        self.switch('cross_chat')
        alias = self.resolve()['alias']
        self.send.side_effect = TimeoutError()
        self.assertEqual(self.call('send',alias=alias,text='hello')['state'],'uncertain')
        self.api.recover()
        self.assertEqual(self.call('send',alias=alias,text='hello')['state'],'uncertain')
        self.send.assert_called_once()


if __name__ == '__main__':
    unittest.main()
