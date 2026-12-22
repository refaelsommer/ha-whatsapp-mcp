"""Synthetic HTTP round trips. No provider, personal archive or credentials."""
from base64 import b64decode
from contextlib import closing
from hashlib import sha256, shake_256
from http.client import HTTPConnection
import json
from pathlib import Path
import secrets
import struct
import subprocess
import sys
import tempfile
from threading import Thread
from time import monotonic, sleep
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / 'whatsapp_mcp'))
import audio_transfer as transfer
from cloud_listener import CloudServer, Handler
from named_chat_reads import ApprovedChatReads, CHAT_MEDIA
from worker_download import READ_BYTES

MiB = 1024 * 1024


class Body:
    """Stream a single PCM WAV without constructing a large buffer."""
    status = 200

    def __init__(self, size):
        self.size = size
        self.pos = 0
        self.digest = sha256()
        self.block = shake_256(b'fixture').digest(READ_BYTES)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def getheader(self, name):
        return {'Content-Length': str(self.size), 'X-Media-Type':'audio/wav'}[name]

    def read(self, n):
        assert n <= READ_BYTES
        block = self.block[:n]
        if self.pos == 0:
            header = struct.pack('<4sI4s4sIHHIIHH4sI', b'RIFF', self.size-8, b'WAVE', b'fmt ',
                                 16, 1, 1, 16000, 32000, 2, 16, b'data', self.size-44)
            block = header + block[len(header):]
        else:
            block = (self.pos.to_bytes(8, 'little') + block[8:])[:n]
        self.pos += len(block)
        self.digest.update(block)
        return block


class Transfer(unittest.TestCase):
    def setUp(self):
        self.reader = ApprovedChatReads(None, None, 'person-a', 'gen', None, lambda _: 'audio', None)
        self.worker = Mock(token='fixture')
        self.reader._authorized_worker = Mock(return_value=self.worker)
        self.connection = Mock(sock=None)
        access = patch('named_chat_reads.WorkerTextClient.connection', return_value=self.connection)
        access.start()
        self.addCleanup(access.stop)
        self.binding = ('person-a', 'gen', 'CHAT_'+'a'*32)

    def tearDown(self):
        audio = self.reader.audio
        with audio.changed:
            audio._drop(audio.current)

    def setup_source(self, size):
        self.body = Body(size)
        self.connection.getresponse.return_value = self.body

    def read(self, **fields):
        args = dict(alias=self.binding[2], message_id='source', audio_output='base64')
        args.update(fields)
        return self.reader.read_media(CHAT_MEDIA, args, self.binding, 'fixture@g.us')

    def test_standing_original_downloads_without_staging_policy(self):
        """Exercise provisioned direct routes, including a non-legacy slot, through real grants."""
        from threading import Lock
        from types import SimpleNamespace
        import chat_permissions
        from accounts import Accounts
        from cloud_catalog import AccountEndpoint
        from named_chats import RESOLVE, bind

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        accounts = Accounts(root)
        chat_permissions.initialize(accounts)
        approvals = SimpleNamespace(accounts=accounts, root=root)
        jid = '123456@g.us'
        previous = None
        for letter, role in (('a', 'read'), ('b', 'write'), ('c', 'read')):
            ref = accounts.add(letter, 'gen-' + letter)
            self.assertEqual(ref, 'person-' + letter)
            generation = accounts.generation(ref)
            worker = Mock(token='fixture')
            worker.process.poll.return_value = None
            workers = SimpleNamespace(account_locks={ref: Lock()}, running={ref: worker})
            base = AccountEndpoint(ref, frozenset({RESOLVE, 'list_messages'}), list, None)
            endpoint = bind(base, dict(token='fixture'), approvals, workers)
            self.assertIn(CHAT_MEDIA, {tool['name'] for tool in endpoint.list_tools()})
            with patch('named_chats.archive_client.query', return_value=[jid]):
                alias = endpoint.call_tool(RESOLVE, dict(name='Fixture'))['structuredContent']['alias']
            args = dict(alias=alias, message_id='source', file_output='original',
                        byte_limit=1024, parallel=True, transfer_key=secrets.token_hex(32))
            def read(**fields):
                return endpoint.call_tool(CHAT_MEDIA, dict(args, **fields))['structuredContent']

            # Resolving a chat and allowing text sends do not authorize files.
            self.connection.reset_mock()
            if previous:
                self.assertEqual(read(alias=previous)['error_code'], 'CHAT_ALIAS_UNRESOLVED')
            previous = alias
            binding = ref, generation, alias
            for permission in ('send_text', role):
                chat_permissions.request(accounts, binding, 'Fixture', [permission])
                with closing(accounts.connect()) as db:
                    key, = db.execute('SELECT id FROM shared_chat_permissions WHERE account=? AND operation=?',
                                      (ref, permission)).fetchone()
                self.assertEqual(read()['error_code'], 'READ_NOT_GRANTED')
                chat_permissions.decide(accounts, key, 'approve')
            self.connection.request.assert_not_called()
            with patch('named_chats.archive_client.query', return_value='document') as archive:
                self.setup_source(1200)
                first = read()
                second = read(byte_offset=1024, window_id=first['window_id'])
                self.assertTrue(second['complete'])
                data = b''.join(b64decode(p['base64'], validate=True) for p in (first, second))
                self.assertEqual(sha256(data).hexdigest(), self.body.digest.hexdigest())
                self.connection.request.assert_called_once()
                chat_permissions.decide(accounts, key, 'revoke')
                self.assertEqual(read()['error_code'], 'READ_NOT_GRANTED')
                chat_permissions.set_account_role(accounts, ref, generation, role)
                self.setup_source(1200)
                first = read()
                # A revocation during the final page's second visibility check
                # overrides even a standing all-chat grant and drops the job.
                def revoke_on_release(*_):
                    if archive.call_count == 2:
                        with closing(accounts.connect()) as db, db:
                            db.execute('INSERT INTO revoked_legacy_scopes VALUES(?,?,?,?,?)',
                                       (ref, generation, 'get_media', 'chat_jid', jid))
                    return 'document'
                archive.reset_mock()
                archive.side_effect = revoke_on_release
                denied = read(byte_offset=1024, window_id=first['window_id'])
                self.assertEqual(denied['error_code'], 'READ_NOT_GRANTED')
                self.assertNotIn('base64', denied)

    def test_original_window(self):
        from transfer_progress import TransferProgress
        progress = self.reader.audio.progress = TransferProgress()
        self.setup_source(4001)
        args = dict(alias=self.binding[2], message_id='source', file_output='original', byte_limit=1024, parallel=True)
        def read(offset, **extra):
            return self.reader.read_media(CHAT_MEDIA, dict(args, byte_offset=offset, **extra), self.binding, 'fixture@g.us')
        with self.assertRaises(ValueError):
            read(0, parallel=1)
        with self.assertRaises(ValueError):
            self.read(parallel=True)
        first = read(0)['structuredContent']
        self.assertEqual(first['window_pages'], 3)
        with self.assertRaises(ValueError):
            read(1024)
        args['window_id'] = first['window_id']
        for extra in (dict(window_id='0'*32), dict(byte_limit=512)):
            self.assertTrue(read(1024, **extra)['isError'])
        for wrong in (1000, 4096):
            self.assertTrue(read(wrong)['isError'])
        self.assertTrue(read(3072)['structuredContent']['complete'])
        self.assertEqual(progress.rows()[0]['current'], 1953)
        self.assertTrue(read(3072)['isError'])
        self.assertFalse(read(1024).get('isError'))
        self.assertFalse(read(2048).get('isError'))
        self.assertEqual(progress.rows()[0]['stage'], 'complete')
        self.assertIsNone(self.reader.audio.current)
        self.assertTrue(read(2048)['isError'])

    def test_window_revocation(self):
        self.setup_source(4096)
        args = dict(alias=self.binding[2], message_id='source', file_output='original', byte_limit=1024, parallel=True)
        def read(**fields):
            return self.reader.read_media(CHAT_MEDIA, dict(args, **fields), self.binding, 'fixture@g.us')
        token = read()['structuredContent']['window_id']
        self.reader.archive = Mock(side_effect=['audio', None])
        reply = read(byte_offset=2048, window_id=token)
        self.assertTrue(reply['isError'])
        self.assertNotIn('base64', str(reply))
        self.assertIsNone(self.reader.audio.current)

    def test_window_client(self):
        for parallel in (False, True):
            self.window_http(9*1024+13, 1024, parallel, 0)

    def window_http(self, size, limit, parallel, delay):
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'clients'))
        self.addCleanup(sys.path.pop, 0)
        from video_document_client import download_document
        self.setup_source(size)
        token = secrets.token_hex(32)
        catalog = Mock()
        def serve(name, args):
            response = self.reader.read_media(CHAT_MEDIA, args, self.binding, 'fixture@g.us')
            sleep(delay)
            return response
        catalog.call_tool.side_effect = serve
        with CloudServer(0, token, catalog) as server, patch.object(Handler, 'trace'):
            thread = Thread(target=server.serve_forever, args=(0.01,))
            thread.start()
            def call(**args):
                params = dict(name='person_a__'+CHAT_MEDIA, arguments=args)
                with closing(HTTPConnection(*server.server_address,timeout=30)) as conn:
                    conn.request('POST','/mcp',json.dumps(dict(jsonrpc='2.0',id=args['byte_offset'],method='tools/call',params=params)),
                                 headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
                    return json.load(conn.getresponse())['result']
            try:
                started = monotonic()
                with download_document(call, self.binding[2], 'source', client_limit=limit, parallel=parallel) as f:
                    elapsed = monotonic()-started
                    digest = sha256()
                    for block in iter(lambda:f.read(MiB), b''):
                        digest.update(block)
                    self.assertEqual(f.tell(), size)
                    self.assertEqual(digest.digest(), self.body.digest.digest())
                self.assertIsNone(self.reader.audio.current)
                return elapsed
            finally:
                server.shutdown()
                thread.join()

    def test_bot_cancel_exact_download(self):
        from responder_context import grok_request
        from transfer_progress import TransferProgress
        progress = self.reader.audio.progress = TransferProgress()
        self.setup_source(8192)
        fields = dict(alias=self.binding[2],message_id='source',transfer_key=secrets.token_hex(32))
        def call(**args):
            return self.reader.read_media(CHAT_MEDIA,dict(fields,**args),self.binding,'fixture@g.us')
        start = call(file_output='original',byte_limit=1024,parallel=True)
        self.assertNotIn(fields['transfer_key'],str(start))
        with self.assertRaises(ValueError):
            call(cancel=True,byte_offset=0)
        with self.assertRaises(ValueError):
            call(cancel=1)
        for wrong in (dict(message_id='other'),dict(transfer_key='0'*64)):
            self.assertTrue(call(cancel=True,**wrong)['isError'])
        with grok_request():
            self.assertTrue(call(cancel=True)['isError'])
        with patch.object(self.reader,'_authorized_worker',return_value=None):
            self.assertTrue(call(cancel=True)['isError'])
        self.assertEqual(progress.rows()[0]['stage'],'reading')
        source = self.reader.audio.current['source']
        outcome = call(cancel=True)
        self.assertTrue(source.closed)
        self.assertFalse(outcome['isError'])
        self.assertEqual(outcome['structuredContent']['reason_code'],'cancelled_by_bot')
        self.assertFalse(outcome['structuredContent']['automatic_retry'])
        self.assertEqual(call(file_output='original',byte_limit=1024,parallel=True,byte_offset=1024,
                              window_id=start['structuredContent']['window_id']),outcome)
        self.assertIsNone(self.reader.audio.current)
        self.assertEqual(progress.rows()[0]['stage'],'cancelled')
        self.assertTrue(call(cancel=True)['isError'])

    def test_dashboard_cancel_download(self):
        from transfer_progress import TransferProgress
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'clients'))
        self.addCleanup(sys.path.pop,0)
        from video_document_client import download_document
        progress = self.reader.audio.progress = TransferProgress()
        self.setup_source(4096)
        offsets = []
        def call(**args):
            offsets.append(args['byte_offset'])
            if args['byte_offset']:
                token = next(iter(progress._controls.values()))[0]
                with patch('accounts.account_is_current',return_value=True):
                    self.assertTrue(progress.cancel(Mock(), token))
            return self.reader.read_media(CHAT_MEDIA,args,self.binding,'fixture@g.us')
        result = download_document(call,self.binding[2],'source',client_limit=1024)
        self.assertEqual(result['reason_code'],'cancelled_by_user')
        self.assertFalse(result['automatic_retry'])
        self.assertEqual(offsets,[0,1024])
        self.assertEqual(progress.rows()[0]['stage'],'cancelled')
        self.assertIsNone(self.reader.audio.current)

    def test_dashboard_cancel_during_preparation(self):
        from threading import Event
        from concurrent.futures import ThreadPoolExecutor
        from transfer_progress import TransferProgress
        progress = self.reader.audio.progress = TransferProgress()
        self.setup_source(2*MiB)
        ready, resume = Event(), Event()
        original = self.body.read
        def blocked(n):
            ready.set()
            resume.wait(5)
            return original(n)
        self.body.read = blocked
        self.connection.sock = Mock()
        self.connection.sock.shutdown.side_effect = lambda _: resume.set()
        with ThreadPoolExecutor(1) as pool:
            request = pool.submit(self.read,byte_limit=1024)
            try:
                self.assertTrue(ready.wait(3))
                token = next(iter(progress._controls.values()))[0]
                with patch('accounts.account_is_current',return_value=True):
                    self.assertTrue(progress.cancel(Mock(),token))
                self.connection.sock.shutdown.assert_called_once()
                reply = request.result(timeout=2)
                self.assertFalse(reply.get('isError'))
                self.assertEqual(reply['structuredContent']['reason_code'],'cancelled_by_user')
                self.assertEqual(self.read(byte_limit=1024),reply)
            finally:
                resume.set()
        self.assertEqual(progress.rows()[0]['stage'],'cancelled')

    def test_queue_original(self):
        from transfer_progress import TransferProgress
        progress = self.reader.audio.progress = TransferProgress()
        self.setup_source(2048)
        args = dict(message_id='source', alias=self.binding[2], file_output='original', byte_limit=1024)
        for offset in (0, 0, 1024):
            if offset:
                source = self.reader.audio.current['source']
            reply = self.reader.read_media(CHAT_MEDIA, dict(args, byte_offset=offset), self.binding, 'fixture@g.us')
            self.assertFalse(reply.get('isError'), str(reply)[:120])
            self.assertEqual(progress.rows(), [dict(account='person-a', direction='download',
                stage='reading' if not offset else 'complete', current=offset+1024, total=2048)])

        self.assertTrue(source.closed)

    def test_bounds(self):
        self.setup_source(2_000_000_001)
        for args in [dict(byte_limit=True), dict(byte_offset=-1), dict(byte_limit=5*MiB+1),
                     dict(byte_offset=0, audio_output='native'), dict(byte_limit=0)]:
            with self.assertRaises(ValueError):
                self.read(**args)
        self.connection.request.assert_not_called()
        self.assertEqual(self.read()['structuredContent']['error_code'], 'AUDIO_TOO_LARGE')
        self.assertEqual(self.body.pos, 0)

    def video_source(self, content):
        self.reader.archive = Mock(return_value='video')
        self.setup_source(len(content))
        self.body.getheader = {'Content-Length':str(len(content)), 'X-Media-Type':'video/mp4'}.__getitem__
        self.body.read = Mock(side_effect=[content])

    def test_video_audio(self):
        with tempfile.TemporaryFile() as mp4:
            subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','color=s=32x32:r=5',
                            '-f','lavfi','-i','sine=d=1:r=16000','-t','1','-c:v','mpeg4','-c:a','aac',
                            '-f','mp4','-fd','1','fd:'], stdout=mp4, check=True)
            mp4.seek(0)
            self.video_source(mp4.read())
        self.assertEqual(self.read()['structuredContent']['error_code'], 'AUDIO_FORMAT_UNSUPPORTED')
        args = dict(audio_output='video_audio')
        first = self.read(**args, byte_limit=1024)
        page = first['structuredContent']
        self.assertEqual(page['next_byte_offset'], 1024)
        self.assertEqual(self.read(**args, byte_offset=1025)['structuredContent']['error_code'], 'AUDIO_OFFSET_INVALID')
        self.reader.archive.return_value = 'audio'
        self.assertEqual(self.read(byte_offset=1024)['structuredContent']['error_code'], 'AUDIO_BUSY')
        self.reader.archive.return_value = 'video'
        last = self.read(**args, byte_offset=1024)
        self.assertTrue(last['structuredContent']['complete'])
        data = b''
        for reply in (first, last):
            p = reply['structuredContent']
            self.assertEqual([item['type'] for item in reply['content']], ['text'])
            self.assertNotIn('base64', reply['content'][0]['text'])
            self.assertEqual((p['source_kind'],p['mime_type'],p['duration_ms']), ('video','audio/ogg',1000))
            part = b64decode(p['base64'], validate=True)
            self.assertEqual(p['chunk_sha256'], sha256(part).hexdigest())
            data += part
        self.assertEqual(data[:4], b'OggS')
        self.assertIn(b'OpusHead', data)
        self.assertEqual((len(data),sha256(data).hexdigest()), (page['bytes'],page['sha256']))
        self.assertEqual(self.read(**args,byte_offset=1024)['structuredContent']['error_code'], 'AUDIO_TRANSFER_EXPIRED')
        self.connection.request.assert_called_once()

    def test_video_gates(self):
        args = dict(audio_output='video_audio')
        self.assertEqual(self.read(**args)['structuredContent']['error_code'], 'VIDEO_FORMAT_UNSUPPORTED')
        self.connection.request.assert_not_called()
        self.video_source(b'broken')
        self.assertEqual(self.read(**args)['structuredContent']['error_code'], 'VIDEO_AUDIO_FAILED')
        for code in ('NO_AUDIO_STREAM', 'AUDIO_DURATION_UNSUPPORTED'):
            self.video_source(b'silent')
            with patch.object(transfer.video_audio, 'extract', side_effect=transfer.TranscriptionError(code)):
                self.assertEqual(self.read(**args)['structuredContent']['error_code'], code)

    def test_video_revocation(self):
        self.video_source(b'fixture')
        def extract(source, output):
            output.write(b'private')
            return 1000
        with patch.object(transfer.video_audio, 'extract', side_effect=extract):
            args = dict(audio_output='video_audio')
            self.assertEqual(self.read(**args,byte_limit=2)['structuredContent']['next_byte_offset'], 2)
            self.reader.archive.side_effect = ['video', None]
            hidden = self.read(**args, byte_offset=2, byte_limit=2)
            self.assertEqual(hidden['structuredContent']['error_code'], 'ATTACHMENT_UNAVAILABLE')
            self.assertNotIn('base64', str(hidden))
            self.reader.archive.side_effect = None
            self.reader._authorized_worker.side_effect = [self.worker, self.worker, None]
            denied = self.read(**args,byte_offset=4)
            self.assertEqual(denied['structuredContent']['error_code'], 'READ_NOT_GRANTED')
            self.assertNotIn('base64', str(denied))

    def test_legacy_and_revocation(self):
        self.setup_source(196608)
        reply = self.read()
        self.assertEqual(len(b64decode(json.loads(reply['content'][0]['text'])['base64'])),196608)
        from transfer_progress import TransferProgress
        progress = self.reader.audio.progress = TransferProgress()
        self.setup_source(5*MiB+2)
        first = self.read()['structuredContent']
        self.assertEqual(first['next_byte_offset'],5*MiB)
        self.assertEqual(self.read(byte_offset=1)['structuredContent']['error_code'],'AUDIO_OFFSET_INVALID')
        self.assertEqual(self.read(message_id='other')['structuredContent']['error_code'],'AUDIO_BUSY')
        self.reader._authorized_worker.side_effect = [self.worker, self.worker, None]
        denied = self.read(byte_offset=5*MiB)
        self.assertEqual(denied['structuredContent']['error_code'], 'READ_NOT_GRANTED')
        self.assertNotIn('base64', str(denied))

        self.assertEqual(progress.rows()[0]['stage'], 'failed')
        self.assertEqual(progress.rows()[0]['current'], 5*MiB)

    def test_probe(self):
        for limit in transfer.PROBE_SIZES:
            reply = transfer.probe({'byte_limit':limit})
            self.assertNotIn('base64', reply['content'][0]['text'])
            p = reply['structuredContent']
            data = b64decode(p['base64'], validate=True)
            self.assertEqual(len(data),limit)
            self.assertEqual(sha256(data).hexdigest(),p['sha256'])
        for args in ({'byte_limit':1}, {'byte_limit':196608,'message_id':'other'}, None):
            with self.assertRaises(ValueError):
                transfer.probe(args)

    def test_retry_cannot_extend_expiry(self):
        self.setup_source(MiB)
        self.read(byte_offset=0, byte_limit=196608)
        expires = self.reader.audio.current['expires']
        self.read(byte_offset=0, byte_limit=8192)
        self.read(byte_offset=8192, byte_limit=8192)
        self.assertEqual(self.reader.audio.current['expires'], expires)
        self.read(byte_offset=16384,byte_limit=MiB)

    def test_idle_expiry(self):
        self.setup_source(MiB)
        with patch.object(transfer,'IDLE_SECONDS',0.2):
            self.assertFalse(self.read(byte_offset=0,byte_limit=196608)['structuredContent']['complete'])
            sleep(0.25)
            self.assertEqual(self.read(byte_offset=196608)['structuredContent']['error_code'],
                             'AUDIO_TRANSFER_EXPIRED')
            self.connection.request.assert_called_once()

    def exercise(self, size, limit, video=False):
        self.setup_source(size)
        mode = dict(audio_output='base64')
        if video == 'file':
            self.reader.archive = Mock(return_value='document')
            self.body.getheader = {'Content-Length':str(size), 'X-Media-Type':'application/zip'}.__getitem__
            mode = dict(file_output='original')
        elif video:
            self.reader.archive = Mock(return_value='video')
            self.body.getheader = {'Content-Length':str(size), 'X-Media-Type':'video/mp4'}.__getitem__
            mode = dict(video_output='original')
        token = secrets.token_hex(32)
        catalog = Mock()
        catalog.call_tool.side_effect = lambda name, args: self.reader.read_media(CHAT_MEDIA, args, self.binding, 'fixture@g.us')
        digest = sha256()
        offset = count = 0
        with CloudServer(0,token,catalog) as server, patch.object(Handler,'trace'):
            thread = Thread(target=server.serve_forever, args=(0.01,))
            thread.start()
            try:
                started = monotonic()
                while offset < size:
                    params = dict(name='person_a__'+CHAT_MEDIA, arguments=dict(
                        alias=self.binding[2], message_id='source', **mode,
                        byte_offset=offset, byte_limit=limit))
                    with closing(HTTPConnection(*server.server_address,timeout=20)) as conn:
                        conn.request('POST','/mcp',json.dumps(dict(jsonrpc='2.0',id=1,method='tools/call',params=params)),
                                     headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
                        reply = json.load(conn.getresponse())['result']
                    p = reply['structuredContent']
                    if p.get('error_code') == 'AUDIO_PREPARING':
                        sleep(p['retry_after_seconds'])
                        continue
                    if video == 'file':
                        self.assertEqual((p['mime_type'],p['source_kind']),('application/zip','file'))
                    self.assertNotIn('base64',reply['content'][0]['text'])
                    data = b64decode(p['base64'],validate=True)
                    self.assertEqual((p['bytes'],p['byte_offset'],p['byte_count']),(size,offset,len(data)))
                    self.assertEqual(p['chunk_sha256'],sha256(data).hexdigest())
                    self.assertEqual(p['sha256'],self.body.digest.hexdigest())
                    digest.update(data)
                    count += 1
                    offset += len(data)
                    self.assertEqual(p['complete'],offset==size)
                    self.assertEqual(p.get('next_byte_offset'),offset if offset<size else None)
                elapsed = monotonic()-started
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(digest.digest(), self.body.digest.digest())
        self.assertEqual(count,(size+limit-1)//limit)
        self.assertIsNone(self.reader.audio.current)
        self.connection.request.assert_called_once()
        self.assertTrue(json.loads(self.connection.request.call_args.args[2])['original'])
        print(size,limit,count,round(elapsed,3),digest.hexdigest()[:12],flush=True)

    def test_original_file(self):
        self.exercise(5*MiB+7,5*MiB,'file')

    def test_original_denials(self):
        self.reader.archive = Mock(return_value='document')
        self.setup_source(2_000_000_001)
        args = dict(alias=self.binding[2], message_id='source', file_output='original')
        def read(**kw):
            return self.reader.read_media(CHAT_MEDIA,args | kw,self.binding,'fixture@g.us')['structuredContent']
        for invalid in [dict(byte_offset=2_000_000_000),dict(file_output='inline'),dict(audio_output='base64'),
                        dict(image_output='base64'),dict(video_output='original')]:
            with self.assertRaises(ValueError):
                read(**invalid)
        self.connection.request.assert_not_called()
        self.assertEqual(read()['error_code'],'FILE_TOO_LARGE')
        self.assertEqual(self.body.pos,0)
        self.setup_source(500)
        self.body.getheader = {'Content-Length':'500','X-Media-Type':'bad header'}.__getitem__
        page = read(byte_limit=50)
        self.assertEqual(page['mime_type'],'application/octet-stream')
        self.reader._authorized_worker.return_value = None
        denied = read(byte_offset=50)
        self.assertEqual(denied['error_code'],'READ_NOT_GRANTED')
        self.assertNotIn('base64',denied)

    def test_original_video(self):
        self.exercise(5*MiB+5000,5*MiB,True)

    def test_original_limits(self):
        self.reader.archive = Mock(return_value='document')
        self.setup_source(2_000_000_001)
        args = dict(alias=self.binding[2], message_id='source', video_output='original')
        with self.assertRaises(ValueError):
            self.read(video_output='original')
        def read():
            return self.reader.read_media(CHAT_MEDIA,args,self.binding,'fixture@g.us')['structuredContent']
        self.assertEqual(read()['error_code'], 'VIDEO_FORMAT_UNSUPPORTED')
        self.body.getheader = {'Content-Length':str(self.body.size), 'X-Media-Type':'video/mp4'}.__getitem__
        self.assertEqual(read()['error_code'], 'VIDEO_TOO_LARGE')
        self.assertEqual(self.body.pos, 0)

    def test_multi_page(self):
        self.exercise(5*MiB+5000,5*MiB)


if __name__ == '__main__':
    if '--full-file' in sys.argv:
        case = Transfer()
        case.setUp()
        try:
            case.exercise(2_000_000_000,5*MiB,'file')
        finally:
            case.tearDown()
            case.doCleanups()
    elif '--measure' in sys.argv:
        import resource
        case = Transfer()
        case.setUp()
        try:
            case.exercise(int(sys.argv[2])*MiB, int(sys.argv[3])*1024, '--video' in sys.argv)
            print('peak_rss', resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        finally:
            case.tearDown()
            case.doCleanups()
    elif '--window-benchmark' in sys.argv:
        size = 1_800_000_000 if '--large' in sys.argv else 100*MiB
        for delay in ((0.05,) if '--large' in sys.argv else (0, 0.25)):
            for parallel in (False, True):
                case = Transfer()
                case.setUp()
                try:
                    elapsed = case.window_http(size,5*MiB,parallel,delay)
                    print(f'{size} bytes, {delay}s simulated delay per call, parallel={parallel}: {elapsed:.3f}s', flush=True)
                finally:
                    case.tearDown()
                    case.doCleanups()
    elif '--benchmark' in sys.argv:
        for limits in ((192*1024,512*1024,MiB,2*MiB,5*MiB), (5*MiB,2*MiB,MiB,512*1024,192*1024)):
            for limit in limits:
                case = Transfer()
                case.setUp()
                try:
                    case.exercise(30*MiB,limit)
                finally:
                    case.tearDown()
                    case.doCleanups()
        case = Transfer()
        case.setUp()
        try:
            case.exercise(800*MiB,5*MiB)
        finally:
            case.tearDown()
            case.doCleanups()
    else:
        unittest.main()
