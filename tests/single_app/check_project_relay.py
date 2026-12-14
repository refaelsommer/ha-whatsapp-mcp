"""No cloud, WhatsApp, Codex account or network required."""
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'clients'))
from project_relay import Relay
import project_broker as broker
from services_provider import ServicesProvider


class RelayTest(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory()))
        ws = base/'shared'
        ws.mkdir()
        self.link = 'https://example.test/dashboard'
        self.route = {'demo':{'url':'https://example.test/answers','secret':'x'*40}}
        self.thread = str(uuid4())
        self.config = dict(project='demo', thread=self.thread, workspace=str(ws),
                           journal=str(base/'journal.sqlite'), links=[self.link],
                           executable=sys.executable,secret=self.route['demo']['secret'])
        self.app = Relay(**self.config)
        self.client = broker.ProjectBroker(self.route)
        self.answer = 'Completed UI work'
        self.app.run = Mock(side_effect=self.events)
        self.http = self.enterContext(patch.object(broker, 'HTTPSConnection')).return_value
        self.http.request.side_effect = self.request

    def events(self, prompt):
        label = re.search(r'PROJECT-[a-f0-9]{32}', prompt)[0]
        return [{'type':'thread.started','thread_id':self.thread},{'type':'turn.started'},
                {'type':'item.completed','item':{'type':'agent_message','text':label+'\n'+self.answer}},
                {'type':'turn.completed'}]

    def request(self, method, path, body, headers):
        start = Mock()
        result = self.app(dict(REQUEST_METHOD=method,CONTENT_TYPE=headers['Content-Type'],
            CONTENT_LENGTH=str(len(body)), HTTP_X_PROJECT_SIGNATURE=headers[broker.SIGNATURE_HEADER],
            **{'wsgi.input':BytesIO(body)}),start)
        status, fields = start.call_args.args
        reply = self.http.getresponse.return_value
        reply.status = int(status[:3])
        reply.getheader.side_effect = dict(fields).get
        reply.read.side_effect = BytesIO(result[0]).read
        reply.length = len(result[0])

    def ask(self, kind='status', ref=None):
        return self.client('demo',ref or uuid4().hex,kind,'he')

    def test_all_kinds_no_member_text(self):
        for kind, answer in [('status','תיקון עיצוב'), ('fields','caption: string'),
                             ('link',self.link), ('overview','UI change, tests passed. caption: string\n'+self.link)]:
            self.answer = answer
            self.assertEqual(answer,self.ask(kind))
            self.assertIn('Hebrew',self.app.run.call_args.args[0])
        self.assertEqual(self.app.run.call_count,4)

    def test_restart_replay(self):
        ref = uuid4().hex
        self.ask(ref=ref)
        self.app = Relay(**self.config)
        self.app.run = Mock()
        with self.assertRaises(RuntimeError):
            self.ask(ref=ref)
        self.app.run.assert_not_called()

    def test_wrong_thread_or_unavailable(self):
        self.thread = str(uuid4())
        with self.assertRaises(RuntimeError):
            self.ask()
        self.thread = self.app.thread
        for value in ('UNAVAILABLE','https://other.test'):
            self.answer = value
            with self.assertRaises(RuntimeError):
                self.ask()

    def test_bad_links(self):
        for kind,value in [('link',self.link+'?token=example'),('overview','Fields only'),
                           ('overview','https://other.test\n'+self.link)]:
            self.answer = value
            with self.assertRaises(RuntimeError):
                self.ask(kind)

    def test_wrong_signature_or_target(self):
        for prop,value in [('secret','y'*40), ('project','other')]:
            self.app = Relay(**dict(self.config, **{prop:value}))
            self.app.run = Mock()
            with self.assertRaises(RuntimeError):
                self.ask()
            self.app.run.assert_not_called()

    def test_commentary_pre_turn_and_missing_overview(self):
        for fault in ('pre-turn','commentary','unavailable'):
            def bad(prompt):
                frames = self.events(prompt)
                if fault == 'pre-turn':
                    frames[1], frames[2] = frames[2], frames[1]
                if fault == 'commentary':
                    frames[2]['item']['phase'] = 'commentary'
                return frames
            self.app.run.side_effect = bad
            self.answer = ('UNAVAILABLE' if fault=='unavailable' else 'Change')+'\n'+self.link
            with self.assertRaises(RuntimeError):
                self.ask('overview')

    def test_configuration(self):
        binding=dict(account='demo',generation='abc',chat='123@g.us',grant_id='id',
                     topic_revision=1,rule_revision=1,default_revision=0,project='demo',
                     kinds=['status'],valid_from=100)
        config=dict(routes=self.route,bindings=[binding])
        load=lambda raw,forbidden=set(): ServicesProvider.member_projects(None,raw,forbidden)
        self.assertTrue(load(json.dumps(config)))
        with self.assertRaises(ValueError):
            load(json.dumps(config),{'x'*40})
        for bad in (dict(config,bindings=[]),dict(config,bindings=[dict(binding,project='other')]),
                    dict(config,bindings=[dict(binding,kinds=['overview'])])):
            with self.assertRaises(ValueError):
                load(json.dumps(bad))


if __name__=='__main__':
    unittest.main()
