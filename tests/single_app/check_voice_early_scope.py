"""Exercise real lease, source selection, progress and finish with only synthetic peers."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from accounts import Accounts
from account_inventory import paired_tools, stamp
from automation_library import AutomationLibrary
from chat_permissions import initialize
from cloud_catalog import AccountEndpoint, CloudCatalog
from invocation_queue import lane_key
from paired_audio import direct_schema
from responder_context import include_verified_source
from scoped_invocation import bind, COMMON
from voice_service import VoiceJobs
from worker_signals import InvocationSourceSocket
from check_voice_whole_prepare import speech, response_client


class EarlyScope(TestCase):
    chat = '100000001@s.whatsapp.net'
    text = 'Example, transcribe this voice note'
    quote = 'audio'
    attachment = 'audio'

    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        accounts = self.accounts = Accounts(root)
        ref = accounts.add('Example', 'generation')
        library = self.library = AutomationLibrary(accounts, [ref])
        key = 'personal-whatsapp-assistant'
        library.call('automation_save', dict(key=key, revision=0, definition=dict(
            schema_version=1, name='Example', instructions='Reply once', accounts=[ref],
            triggers=[], dependencies=[], routes=[], extensions={}, intended_enabled=True)))
        initialize(accounts)
        self.lane = lane_key(key,ref,'generation',self.chat)
        with closing(accounts.connect()) as db, db:
            db.execute('INSERT INTO invocation_lanes VALUES(?,?,?,?,?)',
                       (self.lane, key, ref, 'generation', self.chat))
        self.messages, self.edits = [], []
        allowed = {'react', 'invocation_start', 'invocation_finish', 'message_context', 'typing', 'send_message'}
        endpoint = AccountEndpoint(ref, allowed, lambda: [], self.dispatch)
        profile = dict(notice_edit_key='11'*32, invocation_reactions=True, cloud_write_preflight=True,
                       invocation_source_events=True, token='fixture', send_recipients=[self.chat],
                       signal={'invocation_names':'Example'},
                       invocation_routes={self.chat:dict(automation=key, editable=False, quote_required=True)})
        worker = Mock(token='fixture')
        worker.process.poll.return_value = None
        self.workers = SimpleNamespace(storage=root, running={ref:worker}, voice_jobs=VoiceJobs(), profiles={ref:profile})
        bound = bind(endpoint, profile, SimpleNamespace(accounts=accounts,root=root), library, workers=self.workers)
        self.catalog = CloudCatalog([bound])
        sock = Mock()
        now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        sock.recv.return_value = f'SOURCE1 new {now} source {self.chat}'.encode()
        receiver = InvocationSourceSocket(sock, accounts, ref, 'generation')
        receiver.recv(256)
        self.event = receiver.reference_for([('INVOKE:'+self.chat).encode()])
        self.owner = self.enterContext(patch('archive_client.paired_identity', return_value=self.chat))
        self.enterContext(patch('archive_client.query', side_effect=self.archive))
        self.enterContext(patch('legacy_permissions.blocked',return_value=False))
        self.enterContext(patch('chat_permissions.account_role',return_value='read'))
        self.client = self.enterContext(patch('codex_sends.WorkerTextClient'))
        self.addCleanup(include_verified_source.reset, include_verified_source.set(True))

    def archive(self, root, ref, request):
        self.assertEqual(ref, 'person-a')
        self.assertEqual(request['jid'], self.chat)
        if request['operation'] == 'attachment_visible':  # 0.0.249 checks the quote separately.
            self.assertEqual(request['message_id'], 'audio')
            return self.attachment
        out = dict(verified=True)
        if request.get('include_source_text'):
            out['source_text'] = self.text
        if request['operation'] == 'verify_voice_attachment':
            self.assertEqual(request['attachment_id'], 'audio')
            out['voice_attachment_kind'] = self.attachment
        return out

    def dispatch(self, name, args):
        chat = self.chat
        if name == 'message_context':
            row = dict(id=args['message_id'], chat_jid=chat, from_me=True)
            if row['id'] == 'source':
                row.update(reply_to=self.quote,text=self.text)
            else:
                row.update(media_type='audio',timestamp=(datetime.now(timezone.utc)-timedelta(seconds=5)).strftime('%Y-%m-%dT%H:%M:%SZ'))
            value = dict(chat_jid=chat,target_index=0,messages=[row])
        elif name == 'set_invocation_reaction':
            value = dict(chat_jid=chat,message_id='source',removed=False)
        elif name == 'check_text_send':
            value = dict(jid=chat,reply_chat_jid=chat,reply_id='source',allow_send=True,recipient_allowed=True)
        elif name == 'edit_transfer_notice':
            self.assertEqual((args['chat_jid'],args['reply_to'],args['message_id']), (chat,'source','out1'))
            self.edits.append(args['text'])
            value = dict(chat_jid=chat,id='out1',from_me=True)
        elif name == 'send_message':
            self.assertEqual(args['recipient'], chat)
            self.messages.append(args['text'])
            value = dict(chat_jid=chat,id='out'+str(len(self.messages)),from_me=True)
        else:
            self.assertEqual(name, 'typing')
            value = dict(chat_jid=chat)
        return dict(structuredContent=value)

    def start(self, preflight=True):
        start = self.catalog.call_tool('person_a__invocation_start', dict(
            event_ref=self.event, epoch=0, language='en'))['structuredContent']
        self.assertEqual(start['reply_to']['message_id'], 'audio')
        self.assertNotIn('audio_base64', start)
        self.fence = {k:start[k] for k in ('chat_jid','message_id','epoch','executor_token','event_ref')}
        if preflight:
            self.assertEqual(self.call('preflight'),dict(state='preflight',notice_confirmed=True))
        self.client.assert_not_called()
        self.assertFalse(self.workers.voice_jobs.current)
        return start

    def call(self, action, **kw):
        response = self.catalog.call_tool('person_a__get_invocation_audio',dict(self.fence, progress_action=action, **kw))
        return response['structuredContent']

    def test_control_shapes_and_self_only(self):
        from paired_audio import note_intent
        self.start()
        schema = next(t for t in self.catalog.list_tools() if t['name']=='person_a__get_invocation_audio')
        self.assertIn('early_note', schema['inputSchema']['properties'])
        for tool in (direct_schema(COMMON), *paired_tools()):
            self.assertNotIn('early_note', tool['inputSchema']['properties'])
        for control in ('prepare_note','cancel_note'):
            for kw in (dict(part=0),dict(byte_limit=196608),dict(byte_offset=0),dict(whole=True),
                       dict(window=1),dict(part_sha256='f'*64),dict(early_note=True)):
                with self.assertRaises(ValueError):
                    self.call(control, **kw)
        for kw in (dict(early_note=True),dict(early_note=False, whole=True),dict(early_note=True,whole=True,part=1)):
            with self.assertRaises(ValueError):
                self.call('read', **kw)
        self.owner.return_value = '100000002@s.whatsapp.net'
        self.assertIn('error_code',self.call('prepare_note'))
        self.owner.return_value = self.chat
        self.quote = 'replacement'
        self.assertIn('error_code',self.call('prepare_note'))
        self.quote = 'audio'
        self.text = 'Example, do not transcribe this voice note'
        self.assertIn('error_code',self.call('prepare_note'))
        self.text = EarlyScope.text
        self.attachment = 'document'
        self.assertEqual(self.call('prepare_note'), dict(error_code='ATTACHMENT_UNAVAILABLE'))
        self.assertTrue(note_intent('Example, תמלל את ההקלטה הקצרה', ['Example']))
        self.assertFalse(note_intent('Example, transcribe this voice note NOTE1', ['Example']))
        self.client.assert_not_called()

    def test_unconfirmed_preflight_and_stale_fence(self):
        self.start(preflight=False)
        self.assertIn('error_code',self.call('prepare_note'))
        self.fence['epoch'] += 1
        self.assertIn('error_code',self.call('prepare_note'))
        self.client.assert_not_called()

    def test_cancel_and_restart_cannot_reopen(self):
        self.start()
        began, allow, ended = Event(), Event(), Event()
        def block(*args,download_progress):
            began.set()
            try:
                if not allow.wait(4):
                    raise TimeoutError()
                download_progress(0,1)
            finally:
                ended.set()
        with patch('voice_audio.prepare_whole',side_effect=block) as job:
            try:
                self.assertEqual(self.call('prepare_note'),{'state':'note_accepted'})
                self.assertTrue(began.wait(2))
                self.assertEqual(self.call('prepare_note'),{'state':'note_accepted'})
                self.assertEqual(self.call('cancel_note'),{'state':'note_cancelled'})
            finally:
                allow.set()
                ended.wait(3)
            self.assertIn('error_code',self.call('read',part=0,whole=True,early_note=True))
            self.workers.voice_jobs = VoiceJobs()
            self.assertIn('error_code',self.call('prepare_note'))
            self.assertIn('error_code',self.call('read',part=0,whole=True))
            self.assertIn('error_code',self.call('read',part=0))
            job.assert_called_once()

    def test_dispatch_to_synthetic_finish(self):
        self.check_dispatch(stock=False)

    def test_stock_dispatch_and_real_release_marker(self):
        self.text += ' NOTE2'
        self.check_dispatch(stock=True)

    def check_dispatch(self, stock):
        self.client.return_value = response_client(speech(11), 'audio/ogg')
        with subprocess.Popen(['node', str(Path(__file__).with_suffix('.mjs'))],
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as child:
            def send(obj):
                child.stdin.write(json.dumps(obj)+'\n')
                child.stdin.flush()
            send(dict(event_ref=self.event, generation=stamp('person-a','generation'), chat=self.chat, stock=stock))
            ops = []
            try:
                for row in child.stdout:
                    request = json.loads(row)
                    if 'completed' in request:
                        self.assertTrue(request['completed'], request)
                        print(request)
                        break
                    args = request['args']
                    tool = request['tool']
                    ops.append(args.get('progress_action',args.get('operation',tool)))
                    if tool in ('checkpoint_get','automation_action'):
                        send(self.library.call(tool,args))
                    else:
                        if stock:
                            self.assertFalse({'whole','early_note','window'}.intersection(args))
                        send(self.catalog.call_tool('person_a__'+tool, args))
            finally:
                child.stdin.close()
                child.wait(timeout=5)
        self.assertEqual(child.returncode,0)
        prefix = (['checkpoint_get','message_context','reserve','complete','checkpoint_get','preflight']
                  if stock else ['preflight','prepare_note'])
        self.assertEqual(ops,['invocation_start',*prefix,'read','verify','verify','recognized','invocation_finish'])
        self.client.assert_called_once()
        self.assertEqual(len(self.messages),2)
        self.assertEqual(self.messages[-1],'🤖 Synthetic transcript')
        if not stock:
            self.assertEqual(len(self.edits),4)
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute('SELECT expires FROM automation_runtime WHERE key=?',(self.lane,)).fetchone(),(0,))


if __name__ == '__main__':
    main()
