from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock
sys.path.insert(0, str(Path(__file__).parents[1]/'whatsapp_mcp_gateway'))
from read_policy import utc
from send_ledger import LedgerError, SendLedger
from write_policy import WriteBinding, WriteDenied, WriteGateway, WriteGrant


class WritePolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.ledger = SendLedger(Path(self.temp.name)/'ledger')
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.ledger.close)
        self.now = utc('2026-12-04T10:00:00Z')
        self.bindings=[]
        for account, jid in [('a','100@s.whatsapp.net'),('b','200@s.whatsapp.net')]:
            grant=WriteGrant(account,'approval','AUTO_'+account,jid,'🤖 Test '+account,
                'marker_'+account,'2026-12-04T09:59:00Z','2026-12-04T10:59:00Z',True)
            backend=Mock()
            backend.preflight.return_value={'jid':jid,'reply_chat_jid':jid,
                'reply_id':grant.reply_to,'allow_send':True,'recipient_allowed':True}
            backend.send_text.return_value={'message_id':'receipt_'+account}
            self.bindings.append(WriteBinding(grant,backend))
        self.gateway=self.make()

    def make(self, bindings=None):
        return WriteGateway(self.ledger, self.bindings if bindings is None else bindings, clock=lambda:self.now)

    def begin(self, account='a', key='retry'):
        return self.gateway.call(account,'approved_text_send',{'approval_id':'approval','idempotency_key':key})

    def test_both_accounts_exact_payload_and_concurrent_single_send(self):
        for binding in self.bindings:
            g=binding.grant
            job=self.begin(g.account_id)['job_id']
            with ThreadPoolExecutor(max_workers=8) as pool:
                results=list(pool.map(lambda _: self.gateway.execute(g.account_id,job),range(30)))
            self.assertTrue(all(r['state']=='succeeded' for r in results))
            binding.backend.send_text.assert_called_once_with(recipient=g.canonical_jid,text=g.text,reply_to=g.reply_to)
            self.assertEqual(self.begin(g.account_id)['state'],'succeeded')
            with self.assertRaises(WriteDenied): self.begin(g.account_id,'new_key')

    def test_invalid_caller_scope_or_extra_arguments_never_contact_backend(self):
        for account, tool, args in [('other','approved_text_send',{}),
            ('a','send_message',{}),('a','approved_text_send',{'approval_id':'wrong','idempotency_key':'x'}),
            ('a','approved_text_send',{'approval_id':'approval','idempotency_key':'x','text':'injected'}),
            ('a','approved_text_send',{'approval_id':'approval','idempotency_key':'../x'}),
            ('a','approved_text_status',{'job_id':'unknown'})]:
            with self.assertRaises(WriteDenied): self.gateway.call(account,tool,args)
        for b in self.bindings: self.assertEqual(b.backend.mock_calls,[])

    def test_default_disabled_and_expiry_leave_status_available(self):
        disabled=replace(self.bindings[0].grant,enabled=False)
        gateway=self.make([WriteBinding(disabled,self.bindings[0].backend)])
        self.assertEqual([x['name'] for x in gateway.catalog('a')],['approved_text_status'])
        self.assertEqual(WriteGateway(self.ledger).catalog('a'),[])
        with self.assertRaises(WriteDenied): gateway.call('a','approved_text_send',{'approval_id':'approval','idempotency_key':'key'})
        job=self.begin()['job_id']
        self.now+=timedelta(hours=1)
        self.assertEqual(self.gateway.execute('a',job)['state'],'expired')
        self.assertEqual(self.gateway.call('a','approved_text_status',{'job_id':job})['state'],'expired')
        self.bindings[0].backend.preflight.assert_not_called()

    def test_revocation_or_policy_change_prevents_queued_send(self):
        job=self.begin()['job_id']
        changed=replace(self.bindings[0].grant,text='🤖 changed')
        with self.assertRaises(LedgerError):
            self.make([WriteBinding(changed,self.bindings[0].backend)]).execute('a',job)
        revoked=replace(self.bindings[0].grant,enabled=False)
        self.assertEqual(self.make([WriteBinding(revoked,self.bindings[0].backend)]).execute('a',job)['state'],'cancelled')
        self.bindings[0].backend.send_text.assert_not_called()

    def test_preflight_denials_missing_fields_and_identity_mismatch(self):
        backend=self.bindings[0].backend
        good=dict(backend.preflight.return_value)
        cases=[None,{},dict(good,allow_send=False),dict(good,allow_send=1),
            dict(good,recipient_allowed=False),dict(good,jid='200@s.whatsapp.net'),
            dict(good,reply_chat_jid='200@s.whatsapp.net'),dict(good,reply_id='other')]
        for i,evidence in enumerate(cases):
            grant=replace(self.bindings[0].grant,approval_id='approval'+str(i))
            gateway=self.make([WriteBinding(grant,backend)])
            backend.preflight.return_value=evidence
            job=gateway.call('a','approved_text_send',{'approval_id':grant.approval_id,'idempotency_key':str(i)})['job_id']
            self.assertEqual(gateway.execute('a',job)['state'],'failed_before_dispatch')
        backend.send_text.assert_not_called()

    def test_expiry_during_preflight_stops_send(self):
        backend=self.bindings[0].backend
        evidence=backend.preflight.return_value
        def expire(**kwargs):
            self.now+=timedelta(hours=1)
            return evidence
        backend.preflight.side_effect=expire
        job=self.begin()['job_id']
        self.assertEqual(self.gateway.execute('a',job)['state'],'expired')
        backend.send_text.assert_not_called()

    def test_preflight_error_sanitized_before_dispatch(self):
        self.bindings[0].backend.preflight.side_effect=RuntimeError('private-token')
        result=self.gateway.execute('a',self.begin()['job_id'])
        self.assertEqual(result['state'],'failed_before_dispatch')
        self.assertNotIn('private-token',str(result))
        self.bindings[0].backend.send_text.assert_not_called()

    def test_lost_or_malformed_response_is_unknown_never_retried(self):
        for i,result in enumerate([None,{}, {'message_id':''}, {'message_id':'receipt','secret':'payload'}]):
            backend=Mock()
            backend.preflight.return_value=self.bindings[0].backend.preflight.return_value
            backend.send_text.return_value=result
            grant=replace(self.bindings[0].grant,approval_id='a'+str(i))
            gateway=self.make([WriteBinding(grant,backend)])
            job=gateway.call('a','approved_text_send',{'approval_id':grant.approval_id,'idempotency_key':str(i)})['job_id']
            self.assertEqual(gateway.execute('a',job)['state'],'unknown_outcome')
            gateway.execute('a',job)
            backend.send_text.assert_called_once()
        backend=self.bindings[1].backend
        backend.send_text.side_effect=TimeoutError('credential')
        job=self.begin('b')['job_id']
        self.assertEqual(self.gateway.execute('b',job)['state'],'unknown_outcome')
        self.gateway.execute('b',job)
        backend.send_text.assert_called_once()

    def test_cross_account_job_is_not_dispatchable(self):
        job=self.begin()['job_id']
        with self.assertRaises(LedgerError): self.gateway.execute('b',job)
        with self.assertRaises(WriteDenied): self.gateway.call('b','approved_text_status',{'job_id':job})
        self.assertEqual(self.bindings[1].backend.mock_calls,[])

    def test_invalid_grants_and_hidden_repr(self):
        grant=self.bindings[0].grant
        for changes in ({'text':'missing prefix'},{'text':'🤖'+'x'*2049},{'enabled':1},
                {'reply_to':''},{'canonical_jid':'https://example.com'},
                {'expires_at':'2026-12-05T10:00:00Z'},{'approval_id':'../bad'}):
            with self.assertRaises(WriteDenied): replace(grant,**changes)
        self.assertNotIn(grant.text,repr(grant))
        with self.assertRaises(WriteDenied): self.make([self.bindings[0],self.bindings[0]])


if __name__=='__main__': unittest.main()
