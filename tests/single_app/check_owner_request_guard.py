"""Synthetic cross-chat owner fences against real signal and reservation storage."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from accounts import Accounts
from assignments import RESPONDER
from automation_library import AutomationLibrary
import chat_permissions
from chat_alias import alias_for_chat
from cloud_catalog import cross_account_call
from owner_request_guard import check_origin, make_guard
from responder_context import caller
from worker_signals import InvocationSourceSocket


class OwnerRequestGuard(unittest.TestCase):
    def fixture(self, *, paired=False, group=False, kind='new', bot='dot', origin=None):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.registry = accounts = Accounts(root.name)
        gen = 'gen'
        ref = accounts.add('Synthetic',gen)
        self.library = library = AutomationLibrary(accounts,[ref])
        chat_permissions.initialize(accounts)
        self.addCleanup(caller.reset, caller.set(bot))
        db = self.db = accounts.connect()
        self.addCleanup(db.close)
        owner = '123@s.whatsapp.net'
        chat = origin or ('100@g.us' if group else owner)
        key = 'owner-phone-'+ref if paired else RESPONDER
        self.catalog = SimpleNamespace(local_generations={ref:gen}, invocation_providers={ref:object()},
                                       paired_phones={ref:owner} if paired else {})
        profile = dict(token='fixture',policy='{"grants":[]}',invocation_source_events=True,
                       invocation_routes={owner:dict(automation=key)})
        self.catalog.owner_requests = SimpleNamespace(profiles={ref:profile})
        with db:
            db.execute("INSERT INTO responder(id,mode,url,secret) VALUES (1,?,'','')",(bot,))
            db.execute("INSERT INTO dot_automations VALUES (?,1,?,'{}')",(key,json.dumps({ref:gen})))
            if paired:
                db.execute('CREATE TABLE owner_auto_phones(target,generation,jid)')
                db.execute('INSERT INTO owner_auto_phones VALUES(?,?,?)',(ref,gen,owner))
            if chat != owner:
                alias = alias_for_chat(profile['token'],ref,gen,chat)
                db.execute("INSERT INTO named_aliases VALUES(?,?,?,?)",(ref,gen,alias,chat))
                db.execute("INSERT INTO account_chat_access VALUES(?,'write')",(gen,))
        sock = Mock()
        recv = InvocationSourceSocket(sock,accounts,ref,gen,queue_routes={chat:key})
        stamp = (datetime.now(timezone.utc)-timedelta(seconds=5)).strftime('%Y-%m-%dT%H:%M:%SZ')
        sock.recv.return_value = f'SOURCE1 {kind} {stamp} mid {chat}'.encode()
        recv.recv(256)
        event, = db.execute('SELECT ref FROM invocation_event_refs').fetchone()
        token = 't'*48
        result = library.reserve_verified_invocation(key,ref,gen,chat,'mid',token,0,
                                                     source_event=(kind,stamp),event_ref=event)
        self.start_recovery = result.get('recovery',{})
        self.args = dict(chat_jid=chat,message_id='mid',executor_token=token,epoch=result['lease']['epoch'])
        with db:
            db.execute("UPDATE invocation_delivery SET state='preparing'")
        self.verify = make_guard(self.catalog,ref,gen,self.args)
        self.action = result['action_key']
        self.assertEqual(self.verify(db),self.action)

    def test_direct_grok_per_chat_edit(self):
        self.fixture(kind='edit',bot='grok')
        before = self.db.total_changes
        self.assertEqual(self.verify(self.db),self.action)
        self.assertEqual(self.db.total_changes,before)
        self.db.execute("UPDATE responder SET mode='dot'")
        with self.assertRaises(ValueError):
            self.verify(self.db)

    def test_paired_self(self):
        self.fixture(paired=True,kind='reaction')
        self.db.execute('DELETE FROM owner_auto_phones')
        with self.assertRaises(ValueError):
            self.verify(self.db)

    def test_paired_group(self):
        self.fixture(paired=True,group=True,bot='grok')
        self.db.execute("UPDATE account_chat_access SET role='read'")
        with self.assertRaises(ValueError):
            self.verify(self.db)

    def test_dynamic_origin_after_parent_finish(self):
        self.fixture(group=True)
        self.db.execute("UPDATE invocation_delivery SET state='confirmed',receipt='ok'")
        with self.assertRaises(ValueError):
            self.verify(self.db)
        origin = (self.catalog,self.db,'person-a','gen',self.args['chat_jid'])
        self.assertEqual(check_origin(*origin),RESPONDER)
        self.db.execute("DELETE FROM account_chat_access")
        with self.assertRaises(ValueError):
            check_origin(*origin)

    def test_wrong_request(self):
        self.fixture()
        for patch in [dict(chat_jid='777@g.us'),dict(message_id='other'),dict(epoch=True),dict(epoch=2),
                      dict(executor_token='z'*48),dict(extra=1),dict(epoch=2**63)]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                make_guard(self.catalog,'person-a','gen',self.args | patch)(self.db)
        for var, value in [(cross_account_call,True),(caller,'grok'),(caller,None)]:
            reset = var.set(value)
            try:
                with self.assertRaises(ValueError):
                    self.verify(self.db)
            finally:
                var.reset(reset)
        self.catalog.local_generations.clear()
        with self.assertRaises(ValueError):
            self.verify(self.db)

    def test_recheck_every_step(self):
        self.fixture()
        for change in [
            "UPDATE automation_runtime SET expires=unixepoch()",
            "UPDATE invocation_delivery SET state='finishing'",
            "UPDATE invocation_queue SET deadline=unixepoch()",
            "UPDATE action_executors SET bot='grok'",
            "UPDATE automation_actions SET state='complete'",
            "UPDATE dot_automations SET bindings='{}'",
            "INSERT INTO invocation_outbox(job,action,state) SELECT 'job',action,'queued' FROM invocation_queue",
            "INSERT INTO participant_sources SELECT account,generation,chat,message_id,kind,source_time,'id' FROM invocation_sources",
            "INSERT INTO invocation_user_stops(action,deadline) SELECT action,deadline FROM invocation_queue",
            "INSERT INTO emptied_invocations SELECT action,deadline FROM invocation_queue",
            "INSERT INTO deleting SELECT ref FROM accounts",
            "INSERT INTO revoked_legacy_scopes SELECT account,generation,'send_message','recipient',chat FROM invocation_queue",
            "INSERT INTO revoked_legacy_scopes SELECT account,generation,'message_context','chat_jid',chat FROM invocation_queue",
            "INSERT INTO automation_assignments VALUES('personal-whatsapp-assistant','grok')",
            "INSERT INTO invocation_sources SELECT account,generation,chat,message_id,'edit',datetime('now'),unixepoch() FROM invocation_sources",
            "INSERT INTO context_switch(id,target,phase,revision) VALUES(1,'dot','complete',2)",
            "DELETE FROM invocation_event_refs",
        ]:
            with self.subTest(change=change):
                self.db.execute('SAVEPOINT fixture')
                self.db.execute(change)
                with self.assertRaises(ValueError):
                    self.verify(self.db)
                self.db.execute('ROLLBACK TO fixture')
                self.db.execute('RELEASE fixture')
                self.assertEqual(self.verify(self.db),self.action)


if __name__ == '__main__':
    unittest.main()
