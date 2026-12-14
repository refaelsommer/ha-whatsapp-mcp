"""Exercise the existing lane journal and maintenance lease, no external calls."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from accounts import Accounts
from automation_library import AutomationLibrary
from invocation_queue import lane_key


class SingleUse(unittest.TestCase):
    def test_two_sources_one_marker(self):
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            a = accounts.add('A', 'genA')
            lib = AutomationLibrary(accounts, [a])
            key, chat = 'responder', '100@s.whatsapp.net'
            lane = lane_key(key, a, 'genA', chat)
            def call(name, **args):
                return json.loads(lib.call(name, dict(key=key, **args))['content'][0]['text'])
            call('automation_save', revision=0, definition=dict(schema_version=1,
                 name='Replies', instructions='Reply once', accounts=[a], triggers=[],
                 dependencies=[], routes=[], extensions={}, intended_enabled=True))
            with closing(accounts.connect()) as db, db:
                db.execute('INSERT INTO invocation_lanes VALUES(?,?,?,?,?)', (lane,key,a,'genA',chat))

            def admit(source, token):
                return lib.reserve_verified_invocation(key,a,'genA',chat,source,token,0)
            admin = 'c'*40
            guard = call('automation_lease', operation='claim', epoch=0, executor_token=admin)
            with self.assertRaisesRegex(ValueError,'Previous responder execution outstanding'):
                admit('first','a'*40)
            self.assertEqual(call('automation_lease', operation='release', epoch=guard['epoch'],
                                  executor_token=admin)['expires'],0)
            evidence = {'short1_release':'r79-da1b8201'}
            reads = []
            def child_key(parent):
                return "sub." + sha256((parent + "|short1-r79").encode()).hexdigest()
            for source, token in [('first','a'*40), ('second','b'*40)]:
                job = admit(source, token)
                self.assertEqual(job['runtime_key'],lane)
                epoch = job['lease']['epoch']
                with closing(accounts.connect()) as db, db:
                    db.execute("UPDATE invocation_delivery SET state='preparing' WHERE action=?",
                               (job['action_key'],))
                with self.assertRaisesRegex(ValueError,'Invocation lease active'):
                    call('automation_lease', operation='claim', epoch=0, executor_token=admin)
                def markers():
                    journal = call('checkpoint_get')['invocation_lanes'][lane]['actions']
                    self.assertEqual(sum(x['action_key']==job['action_key'] and x['state']=='reserved'
                                         for x in journal),1)
                    return [x for x in journal if x['evidence'].get('short1_release')==evidence['short1_release']]
                if not markers():
                    def child(op):
                        return call('automation_action', operation=op, epoch=epoch, executor_token=token,
                                    action_key='short1-r79', evidence=evidence)
                    self.assertTrue(child('reserve')['may_execute'])
                    self.assertFalse(child('reserve')['may_execute'])
                    self.assertEqual(child('complete')['state'],'complete')
                    self.assertEqual(markers(), [dict(action_key=child_key(job['action_key']),
                                                       state='complete', evidence=evidence)])
                    reads.append(source)
                lib.finish_invocation_action(key,a,'genA',chat,source,token,epoch,{'receipt':'fixture-'+source},
                                             job['checkpoint_revision'],job['checkpoint'],release=True)
                lib = AutomationLibrary(accounts, [a])
            self.assertEqual(reads,['first'])
            # Both messages have receipts. Only the original parent attested by
            # the salted child may be attributed to this one-time attempt.
            journal = call('checkpoint_get')['invocation_lanes'][lane]['actions']
            marker, = [x for x in journal if x['evidence'] == evidence]
            parents = [x for x in journal if x['action_key'].startswith('invoke.')]
            self.assertEqual(len(parents), 2)
            linked, = [x for x in parents if child_key(x['action_key']) == marker['action_key']]
            self.assertEqual(linked['state'], 'complete')
            self.assertEqual(linked['evidence'], {'receipt':'fixture-first'})


if __name__=='__main__':
    unittest.main()
