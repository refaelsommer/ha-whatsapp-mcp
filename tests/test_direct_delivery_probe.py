from dataclasses import replace
from datetime import timedelta
from pathlib import Path
import sys
import subprocess
import json
import tempfile
import unittest
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from direct_delivery_probe import DirectDeliveryProbe, Binding, WriteBinding, utc
from read_policy import ReadScope
from write_policy import WriteGrant
from send_ledger import SendLedger


class DirectProbeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.directory=Path(self.temp.name)/'ledger'
        self.ledger=SendLedger(self.directory)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(lambda:self.ledger.close())
        self.now=utc('2026-12-04T10:00:00Z')

    def fixture(self, reverse=False):
        sender,receiver=('person-b','person-a') if reverse else ('person-a','person-b')
        sender_jid,receiver_jid=('200@s.whatsapp.net','100@s.whatsapp.net') if reverse else ('100@s.whatsapp.net','200@s.whatsapp.net')
        grant=WriteGrant(sender,'probe_approval','AUTO_TARGET',receiver_jid,'🤖 Cloud direct probe '+'a'*32,
                         'quoted_fixture','2026-12-04T10:00:00Z','2026-12-04T10:01:00Z',True)
        scope=ReadScope(receiver,'AUTO_SOURCE',sender_jid,grant.starts_at,grant.expires_at,grant.expires_at,True)
        writer=Mock();reader=Mock()
        writer.preflight.return_value=dict(jid=receiver_jid,reply_chat_jid=receiver_jid,reply_id=grant.reply_to,
                                          allow_send=True,recipient_allowed=True)
        writer.send_text.return_value=dict(message_id='receipt')
        reader.resolve.return_value=dict(jid=sender_jid,name='Fixture')
        message=dict(chat_jid=sender_jid,id='receipt',timestamp=grant.starts_at,text=grant.text,from_me=False)
        response=dict(chats=[dict(jid=sender_jid,messages=[message])],total=1,truncated=False)
        reader.recent.return_value=response
        return grant,scope,writer,reader,response,sender_jid,receiver_jid

    def make(self, fixture):
        grant,scope,writer,reader,_,sender_jid,receiver_jid=fixture
        def sleep(_):self.now+=timedelta(seconds=1)
        return DirectDeliveryProbe(self.ledger,WriteBinding(grant,writer),Binding(scope,reader),
            sender_self_jid=sender_jid,receiver_self_jid=receiver_jid,clock=lambda:self.now,sleep=sleep)

    def test_both_directions_one_send_and_receipt_observation_never_proves_dot(self):
        for reverse in (False,True):
            fixture=self.fixture(reverse);probe=self.make(fixture)
            first=probe.run('same_request');second=probe.run('same_request')
            self.assertEqual(first,second)
            self.assertTrue(first['direct_delivery_observed'])
            for key in ('owner_invocation_verified','slack_wake_verified','dot_cloud_execution_verified','reply_verified'):
                self.assertFalse(first[key])
            fixture[2].send_text.assert_called_once_with(recipient=fixture[0].canonical_jid,text=fixture[0].text,reply_to=fixture[0].reply_to)
            self.assertNotIn('100@s',str(first));self.assertNotIn('Cloud direct probe',str(first))

    def test_unknown_send_is_never_replayed_even_after_restart(self):
        fixture=self.fixture();fixture[2].send_text.side_effect=TimeoutError('PRIVATE')
        probe=self.make(fixture)
        self.assertEqual(probe.run('same')['result'],'unknown_outcome')
        self.ledger.close();self.ledger=SendLedger(self.directory)
        result=self.make(fixture).run('same')
        self.assertEqual(result['result'],'unknown_outcome')
        self.assertNotIn('PRIVATE',str(result))
        fixture[2].send_text.assert_called_once()
        fixture[3].recent.assert_not_called()

    def test_polling_bound_and_expiration_never_send_again(self):
        fixture=self.fixture();fixture[3].recent.return_value=dict(chats=[],total=0,truncated=False)
        result=self.make(fixture).run('same',observations=3)
        self.assertEqual(result['result'],'receipt_not_observed')
        self.assertEqual(result['observations'],3)
        fixture[2].send_text.assert_called_once()
        self.now=utc(fixture[0].expires_at)
        result=self.make(fixture).run('same')
        self.assertEqual(result['result'],'outside_approved_window')
        self.assertEqual(fixture[3].recent.call_count,3)

    def test_wrong_direction_receipt_truncation_and_duplicates_cannot_pass(self):
        fixture=self.fixture();probe=self.make(fixture)
        response=fixture[4];msg=response['chats'][0]['messages'][0]
        for field,value in [('id','wrong_receipt'),('from_me',True)]:
            previous=msg[field];msg[field]=value
            self.assertEqual(probe.run('same')['result'],'receipt_or_direction_mismatch')
            msg[field]=previous
        response['truncated']=True
        self.assertEqual(probe.run('same')['result'],'observation_incomplete')
        response['truncated']=False
        response['chats'][0]['messages'].append(dict(msg,id='duplicate'));response['total']=2
        self.assertEqual(probe.run('same')['result'],'duplicate_marker_observed')
        fixture[2].send_text.assert_called_once()

    def test_cli_rejects_private_malformed_input_without_network_or_echo(self):
        script=Path(__file__).parents[1]/'scripts/direct_delivery_probe.py'
        for raw in ('{"write_grant":"PRIVATE"}', 'PRIVATE'*10000, '['*2000):
            target=Path(self.temp.name)/'unused'
            result=subprocess.run([sys.executable,str(script),'--ledger-directory',str(target)],
                                  input=raw,text=True,capture_output=True)
            self.assertEqual(result.returncode,2)
            self.assertEqual(result.stderr,'')
            self.assertNotIn('PRIVATE',result.stdout)
            self.assertFalse(json.loads(result.stdout)['direct_delivery_observed'])
            self.assertFalse(target.exists())

    def test_scope_and_marker_binding_rejected_before_adapters_are_called(self):
        fixture=self.fixture()
        for index,changed in [(0,replace(fixture[0],text='🤖 different')),
                              (0,replace(fixture[0],canonical_jid='999@s.whatsapp.net')),
                              (1,replace(fixture[1],canonical_jid='999@s.whatsapp.net')),
                              (1,replace(fixture[1],account_id='person-a')),
                              (1,replace(fixture[1],until='2026-12-04T10:00:30Z'))]:
            altered=list(fixture);altered[index]=changed
            with self.assertRaises(ValueError):self.make(altered)
        fixture[2].preflight.assert_not_called();fixture[3].recent.assert_not_called()


if __name__=='__main__':unittest.main()
