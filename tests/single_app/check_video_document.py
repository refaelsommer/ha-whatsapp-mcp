"""Synthetic end-to-end staging through the real private socket and a receipt stub."""
import hashlib
import io
import zipfile
import base64
import threading
import http.client
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/x) for x in ('whatsapp_mcp', 'clients', 'candidates')]
import video_upload
from transfer_progress import TransferProgress
from cloud_listener import CloudServer, Handler
import drive_admin
import video_document as video
from media_admission import MediaAdmissionPolicy
from media_ledger import MediaLedger
from media_manager import MediaManager
from media_payload import PayloadPool
from media_rpc import MediaSocket
from video_document_client import download_document, stage_document, stage_video

JID = '12345@g.us'
BINDING = ('person-a','gen','alias')
NOW = int(time.time())


class CoordinatorFixture(unittest.TestCase):
    account = "person-a"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        policy = MediaAdmissionPolicy(self.account,'ok',(JID,),NOW-60,NOW+7200,video.MAX_BYTES,1,3600)
        ledger = MediaLedger(root/'ledger')
        self.addCleanup(ledger.close)
        pool = self.pool = PayloadPool(root, video.MAX_BYTES)
        self.addCleanup(pool.close)
        provider = Mock(requires_dispatch_identity=False)
        provider.preflight.return_value = True
        self.count = 0
        self.capture = None
        def send(grant, read):
            digest = hashlib.sha256()
            off = 0
            while off < grant.size:
                part = read(off, video.CHUNK_BYTES)
                digest.update(part['data'])
                if self.capture is not None:
                    self.capture.write(part['data'])
                off = part['next_offset']
            self.assertEqual((off,digest.hexdigest()),(grant.size,grant.sha256))
            self.delivered = grant.filename, grant.mime_type, off, digest.hexdigest()
            self.count += 1
            return 'receipt'
        provider.send.side_effect = send
        self.manager = MediaManager(policy,ledger,pool,provider)
        listener = MediaSocket(root/'rpc.sock', self.manager, protocol='v2')
        listener.start()
        self.addCleanup(listener.close)
        self.service = Mock(ref='person-a',generation='gen',caption_prefix='')
        self.service.workers.transfer_progress = TransferProgress()
        self.service.endpoint.allowed_tools = {'send_media'}
        worker = self.service.workers.running.get.return_value
        worker.process.poll.return_value = worker.media.poll.return_value = None
        grants = [dict(tool=op,starts_at='2020-01-01T00:00:00Z',expires_at='9999-01-01T00:00:00Z',
                       argument_scope='constrained' if op in ('send_media','drive_begin') else 'all_arguments',
                       arguments={'recipient':[JID]}) for op in ('send_media',)]
        self.service.profile = dict(token='test',policy=json.dumps(dict(grants=grants)))
        import socket
        connect = socket.socket.connect
        self.enterContext(patch.object(socket.socket,'connect',lambda s, addr: connect(s,str(root/'rpc.sock') if s.family == socket.AF_UNIX else addr)))
        self.enterContext(patch('media_rpc._trusted_peer', return_value=True))

    def invoke(self, stage, **args):
        return video.write(self.service,None,BINDING,JID,dict(kind='document',stage=stage,**args))['structuredContent']



class StandingChat(CoordinatorFixture):
    account = 'person-b'

    def test_standing_chat_outside_legacy_recipients(self):
        import check_hosted_catalog as hosted
        from cloud_catalog import cross_account_call
        host = hosted.HostedCatalog()
        self.addCleanup(host.doCleanups)
        host.setUp()
        ref = 'person-b'
        self.assertNotIn(hosted.CHAT[ref], self.manager.policy.recipients)
        routes, profiles, approvals, library = host.policy_fixture
        profiles[ref]['media'] = dict(config=dict(policy=dict(caption_prefix='🤖')))
        host.workers.running[ref].media = Mock()
        host.workers.running[ref].media.poll.return_value = None
        catalog = hosted.configured_catalog(routes, profiles, approvals, library, workers=host.workers)
        catalog.library = library
        runtime = hosted.GrokRuntime(catalog)
        descriptions = {t['name']:t['description'] for t in runtime.list_tools()}
        self.assertIn('Staged caption must start with 🤖', descriptions['person_b__write_approved_chat'])
        self.assertNotIn('Staged caption must start with 🤖', descriptions['person_a__write_approved_chat'])
        alias = host.invoke('person_b__resolve_chat_by_name', name='Fixture')['alias']
        def call(**fields):
            return runtime.call_tool('person_b__write_approved_chat', dict(alias=alias, operation='send_media',
                arguments=dict(kind='document', **fields)))['structuredContent']
        data = b'%PDF-1.7' + bytes(679766)
        digest = hashlib.sha256(data).hexdigest()
        begin = dict(stage='begin', filename='sample.pdf', caption='🤖', mime_type='application/pdf',
                     size=len(data), sha256=digest, request_key='fixture')
        def role(value):
            hosted.chat_permissions.set_account_role(host.accounts, ref, ref, value)
        oversized = dict(data='A' * (1024**2 + 4), file_name='sample.pdf', mime_type='application/pdf')
        role('read')
        self.assertEqual(call(**begin)['error_code'], 'WRITE_NOT_GRANTED')
        self.assertEqual(call(**oversized)['error_code'], 'WRITE_NOT_GRANTED')
        role('write')
        # In-process callers still get the limit and the authorized original-file route.
        large = call(**oversized)
        self.assertEqual(large['error_code'], 'INLINE_UPLOAD_TOO_LARGE')
        self.assertEqual((large['limit_scope'],large['limit_bytes']), ('inline_request', 1024**2))
        self.assertFalse(large['automatic_retry'])
        for field in ('write_approved_chat','operation=send_media','stage=begin','2000000000'):
            self.assertIn(field, large['next_step'])
        self.assertNotIn(alias, str(large))
        self.assertNotIn('sample.pdf', str(large))
        self.assertEqual(call(data=base64.b64encode(data).decode(),file_name='sample.pdf',
                              mime_type='application/pdf')['id'], 'receipt')
        self.assertEqual(call(**dict(begin,caption=''))['error_code'], 'INVALID_DOCUMENT_METADATA')
        token = cross_account_call.set(True)
        try:
            self.assertEqual(call(**begin)['error_code'], 'VIDEO_DOCUMENT_UNAVAILABLE')
            self.assertNotIn('stage=begin',call(**oversized)['next_step'])
        finally:
            cross_account_call.reset(token)
        from contextlib import closing
        for op in ('drive_begin','send_media'):
            with closing(host.accounts.connect()) as db, db:
                db.execute('INSERT INTO revoked_legacy_scopes VALUES (?,?,?,?,?)',
                           (ref,host.accounts.generation(ref),op,'recipient',hosted.CHAT[ref]))
            self.assertEqual(call(**begin)['error_code'], 'VIDEO_DOCUMENT_UNAVAILABLE')
            self.assertNotIn('stage=begin',call(**oversized)['next_step'])
            with closing(host.accounts.connect()) as db, db:
                db.execute('DELETE FROM revoked_legacy_scopes WHERE account=? AND operation=?',(ref,op))
        self.assertFalse(self.pool.jobs)
        start = call(**begin)
        handle = dict(job=start['job'],proof=start['proof'])
        chunk = dict(stage='chunk',**handle,data_base64=base64.b64encode(data).decode(),offset=0,sha256=digest)
        self.assertEqual(call(**chunk)['received'], len(data))
        role('read')
        self.assertEqual(call(stage='commit',**handle)['error_code'], 'WRITE_NOT_GRANTED')
        self.assertFalse(self.manager.pending())
        self.assertEqual(self.count,0)

        self.manager.cancel(start['job'])
        # A distinct authorized file via explicit chat-only Write, no Drive.
        role('individual')
        host.invoke('person_b__request_chat_permissions', alias=alias,operations=['write'])
        with closing(host.accounts.connect()) as db:
            key, = db.execute("SELECT id FROM shared_chat_permissions WHERE account=? AND operation='write'", (ref,)).fetchone()
        hosted.chat_permissions.decide(host.accounts,key,'approve')
        data = b'%PDF-1.7' + bytes(2*1024*1024)
        digest = hashlib.sha256(data).hexdigest()
        start = call(**dict(begin,request_key='larger',size=len(data),sha256=digest))
        handle = dict(job=start['job'],proof=start['proof'])
        self.assertEqual(call(stage='chunk',**handle,offset=0,sha256=digest,
                              data_base64=base64.b64encode(data).decode())['received'],len(data))
        self.assertEqual(call(stage='commit',**handle)['state'],'verified')
        self.manager.execute(start['job'])
        self.assertEqual(call(stage='status',**handle)['receipt'],'receipt')
        self.assertEqual(self.count,1)
        self.assertFalse(self.pool.jobs)


class Test(CoordinatorFixture):
    def setUp(self):
        super().setUp()
        self.revoked = self.enterContext(patch('legacy_permissions.blocked',return_value=False))

    def test_document_page_and_caption_limits_are_separate(self):
        from cloud_listener import NORMAL_REQUEST_BYTES
        from chat_payloads import MAX_INLINE_BASE64_LENGTH
        from media_rpc import MAX_BODY
        from video_document_client import LIMIT, MAX_PAGE
        from worker_media import standing_profile
        self.assertEqual(NORMAL_REQUEST_BYTES, MAX_INLINE_BASE64_LENGTH)
        self.assertEqual(video.MAX_BYTES, LIMIT)
        self.assertEqual(video.MAX_BYTES, PayloadPool.MAX_DOCUMENT)
        self.assertEqual(video_upload.PAGE_BYTES, MAX_PAGE)
        self.assertEqual(video.CHUNK_BYTES, PayloadPool.MAX_CHUNK)
        self.assertLess(4*((video.CHUNK_BYTES + 2)//3) + video_upload.ENVELOPE_BYTES, MAX_BODY)
        args = dict(request_key='test', filename='v.pdf', mime_type='application/pdf',
                    size=video.MAX_BYTES, sha256='0'*64, caption='🤖'*512)
        self.service.profile['media'] = standing_profile('person-a')
        policy = self.service.profile['media']['config']['policy']
        with patch.object(drive_admin, 'media_call') as coordinator:
            for change, scope, limit in (({'size':video.MAX_BYTES+1},'document',video.MAX_BYTES),
                                         ({'caption':args['caption']+'א'},'caption',2048)):
                detail = self.invoke('begin', **(args|change))
                self.assertEqual((detail['limit_scope'],detail['limit_bytes']), (scope,limit))
                self.assertFalse(detail['automatic_retry'])
                self.assertTrue(detail['reason'] and detail['next_step'])
            policy['max_file_bytes'] = 1024
            self.assertEqual(self.invoke('begin',**args)['limit_bytes'],1024)
            coordinator.assert_not_called()
        policy['max_file_bytes'] = video.MAX_BYTES
        begin = self.invoke('begin', **args)
        self.assertEqual(begin['size'], video.MAX_BYTES)
        self.assertEqual(begin['chunk_bytes'], video_upload.PAGE_BYTES)
        handle = dict(job=begin['job'], proof=begin['proof'])
        # A page one byte too large can share the same encoded length as a valid page.
        raw = bytes(video_upload.PAGE_BYTES+1)
        over = self.invoke('chunk',offset=0,data_base64=base64.b64encode(raw).decode(),
                           sha256=hashlib.sha256(raw).hexdigest(),**handle)
        self.assertEqual((over['limit_scope'],over['limit_bytes']),('chunk',video_upload.PAGE_BYTES))
        self.assertIn('stage=status',over['next_step'])
        self.assertNotIn(handle['proof'],str(over))
        self.assertFalse(over['automatic_retry'])
        self.assertEqual(self.manager.payloads.status('person-a',begin['job'])['received'],0)
        self.assertEqual(self.invoke('cancel',**handle)['state'],'cancelled')
        self.assertFalse(self.pool.jobs)
        self.assertEqual(self.count,0)

    def test_denials(self):
        self.assertEqual(video.MAX_BYTES, 2_000_000_000)
        args = dict(request_key='test',filename='v.mp4',mime_type='video/mp4',size=video.MAX_BYTES+1,
                    sha256='0'*64,caption='')
        self.assertEqual(self.invoke('begin',**args)['error_code'],'INVALID_VIDEO_STAGE')
        args['size'] = 100
        begin = self.invoke('begin',**args)
        handle = dict(job=begin['job'],proof=begin['proof'])
        self.assertEqual(begin,self.invoke('begin',**args))
        self.assertIn('error_code',self.invoke('commit',**handle))
        self.assertIn('error_code',self.invoke('chunk',offset=0,data_base64='YQ==',sha256='0'*64,**handle))
        self.assertIn('error_code',self.invoke('commit',job=handle['job'],proof='fake'))
        self.revoked.return_value = True
        self.assertIn('error_code',self.invoke('commit',**handle))
        self.revoked.return_value = False
        self.invoke('chunk',offset=0,data_base64='YQ==',sha256=hashlib.sha256(b'a').hexdigest(),**handle)
        stream = next(iter(self.pool.jobs.values()))['file']
        self.assertEqual(stream.tell(), 1)
        stopped = self.invoke('cancel',**handle)
        self.assertTrue(stream.closed)
        self.assertFalse(self.pool.jobs)
        self.assertFalse(self.manager.controllers)
        self.assertEqual(stopped['state'],'cancelled')
        self.assertEqual(stopped['reason_code'],'cancelled_by_bot')
        self.assertEqual(self.invoke('status', **handle)['reason_code'],'cancelled_by_bot')
        self.assertFalse(stopped['automatic_retry'])
        self.assertEqual(self.service.workers.transfer_progress.rows()[0]['stage'], 'cancelled')
        self.assertEqual(self.count,0)

    def test_dashboard_cancel_upload(self):
        progress = self.service.workers.transfer_progress
        handle = {}
        steps = []
        def call(alias, operation, arguments):
            steps.append(arguments['stage'])
            if arguments['stage']=='chunk':
                accounts = Mock()
                with patch('accounts.account_is_current',return_value=True):
                    token = progress.rows()[0]
                    self.assertEqual(token['stage'],'receiving')
                    key = ('person-a','upload',('gen',handle['job']))
                    self.assertTrue(progress.cancel(accounts,progress._controls[key][0]))
            reply = video.write(self.service,None,BINDING,JID,arguments)
            self.assertFalse(reply.get('isError'))
            return reply
        outcome = stage_document(call,'alias',io.BytesIO(b'fixture'),'sample.zip','fixture',
                                 checkpoint=handle.update,client_limit=2)
        self.assertEqual(steps,['begin','chunk'])
        self.assertEqual(outcome['reason_code'],'cancelled_by_user')
        self.assertFalse(outcome['automatic_retry'])
        for stage in ('status','commit'):
            self.assertEqual(self.invoke(stage,**handle),outcome)
        self.assertEqual(self.manager.status(handle['job'])['state'],'cancelled')
        self.assertFalse(self.pool.jobs)
        self.assertFalse(self.manager.controllers)
        self.assertEqual(progress.rows()[0]['stage'],'cancelled')
        self.assertEqual(self.count,0)

    def test_page_atomic_validation(self):
        data = b'x' * (video.CHUNK_BYTES + 7)
        digest = hashlib.sha256(data).hexdigest()
        initial = self.invoke('begin', request_key='test', filename='v.mp4', mime_type='video/mp4',
                              size=len(data), sha256=digest, caption='')
        handle = dict(job=initial['job'], proof=initial['proof'])
        args = dict(offset=0, data_base64=base64.b64encode(data).decode(), sha256=digest, **handle)
        for bad in [dict(offset=1), dict(sha256='f'*64), dict(data_base64='!!!!'),dict(proof='invalid')]:
            self.assertIn('error_code',self.invoke('chunk',**(args | bad)))
            self.assertEqual(self.manager.payloads.status('person-a',initial['job'])['received'],0)
        self.assertEqual(self.invoke('chunk',**args)['received'],len(data))
        self.assertEqual(self.invoke('cancel',**handle)['state'],'cancelled')
        self.assertEqual(self.count,0)

    def test_large_http(self):
        from named_chats import video_upload as protocol
        key = 't'*48
        catalog = Mock()
        catalog.call_tool.side_effect = lambda name,args: protocol.probe(args)
        with CloudServer(0,key,catalog) as server, patch.object(Handler,'trace'):
            thread = threading.Thread(target=server.serve_forever,args=(.01,))
            thread.start()
            try:
                def call(body):
                    conn = http.client.HTTPConnection(*server.server_address)
                    try:
                        conn.request('POST','/mcp',body,{'Content-Type':'application/json','Authorization':'Bearer '+key})
                        res = conn.getresponse()
                        return res.status,res.read()
                    finally:
                        conn.close()
                def envelope(size):
                    data = bytes(size)
                    fields = dict(kind='document',stage='probe',data_base64=base64.b64encode(data).decode(),
                                  sha256=hashlib.sha256(data).hexdigest())
                    params = dict(name='person_a__write_approved_chat',arguments=dict(alias=protocol.PROBE_ALIAS,
                                  operation='send_media',arguments=fields))
                    return json.dumps(dict(id=1,jsonrpc='2.0',method='tools/call',params=params)).encode()
                body = envelope(1024**2)
                for invalid in (body.replace(b'probe',b'commit'),body.replace(b'person_a__',b'person_a_on_person_b__'),
                                body.replace(b'send_media',b'send_message'),body.replace(b'data_base64',b'text'),
                                body.replace(b'"stage":',b'"stage":"commit","stage":')):
                    self.assertEqual(call(invalid)[0],413)
                catalog.call_tool.assert_not_called()
                for size in (1024**2, 2*1024**2, 5*1024**2):
                    status, raw = call(envelope(size))
                    self.assertEqual(status,200)
                    value = json.loads(raw)['result']['structuredContent']
                    self.assertEqual(value,dict(state='probe_only',bytes=size,sha256=hashlib.sha256(bytes(size)).hexdigest()))
                self.assertEqual(protocol.PAGE_BYTES, 5*1024**2)
                status, raw = call(envelope(protocol.PAGE_BYTES+1))
                self.assertTrue(status==413 or json.loads(raw)['result']['isError'])
                self.assertEqual(self.count,0)
            finally:
                server.shutdown()
                thread.join()

    def test_download_document(self):
        from audio_transfer import page_response
        data = bytes(range(256))
        def read(**args):
            self.assertEqual(args['file_output'], 'original')
            offset = args['byte_offset']
            meta = dict(source_kind='file',mime_type='application/octet-stream',bytes=len(data),
                        sha256=hashlib.sha256(data).hexdigest())
            if offset == 0:
                meta['next_byte_offset'] = 128
            page = page_response(meta,data[offset:offset+128],offset)
            if offset == 128:
                page['structuredContent'].update(changed)
            return page
        changed = {}
        with download_document(read,'alias','mid',client_limit=128) as f:
            self.assertEqual(f.read(),data)
        for changed in [dict(sha256='0'*64), dict(chunk_sha256='0'*64), dict(byte_offset=1),
                        dict(complete=False), dict(bytes=2_000_000_001), dict(next_byte_offset=256)]:
            with self.assertRaises(ValueError):
                download_document(read,'alias','mid',client_limit=128)

    def test_streaming_decoder_and_lost_batch(self):
        from audio_transfer import page_response
        import video_document_client as client
        limit = 5 * 1024 * 1024
        data = b'x' * (limit + 7)
        meta = dict(source_kind='file',mime_type='application/zip',bytes=len(data),
                    sha256=hashlib.sha256(data).hexdigest())
        def read(**args):
            offset = args['byte_offset']
            return page_response(dict(meta, **({'next_byte_offset':limit} if not offset else {})),
                                 data[offset:offset+limit], offset)
        decode = base64.b64decode
        def bounded(encoded, **kw):
            self.assertLessEqual(len(encoded), client.BASE64_BLOCK)
            return decode(encoded, **kw)
        with patch.object(client.base64, 'b64decode', side_effect=bounded):
            with download_document(read, 'alias', 'mid') as output:
                self.assertEqual(output.read(), data)

        # Simulate a lost reply after the server has consumed page 8.
        offsets = []
        payload = bytes(range(13))
        def lost(**args):
            offset = args['byte_offset']
            offsets.append(offset)
            if offset == 8:
                raise ConnectionError('lost page')
            info = dict(meta, bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest(),
                        window_id='a'*32, window_pages=3, next_byte_offset=offset+1)
            return page_response(info,payload[offset:offset+1],offset)
        partial = tempfile.TemporaryFile()
        with patch.object(tempfile, 'TemporaryFile', return_value=partial):
            with self.assertRaisesRegex(ConnectionError, 'lost page'):
                download_document(lost, 'alias', 'mid', parallel=True, client_limit=1)
        self.assertTrue(partial.closed)
        self.assertEqual(sorted(offsets),list(range(10)))

    def test_metadata(self):
        for name, mime in [('../a.zip','application/zip'),('..','text/plain'),('x'*129,'text/plain'),
                           ('a','text/plain; charset=utf8'),('a','image/png\n'),('a',None),('a', 'x/'+'y'*255)]:
            response = self.invoke('begin',filename=name,mime_type=mime,request_key='bad',size=1,
                                   sha256='a'*64,caption='')
            self.assertEqual(response['error_code'],'INVALID_DOCUMENT_METADATA')
            self.assertTrue(response['reason'])
        self.assertEqual(self.count,0)

    def document(self, name, data, mime=None, **options):
        def call(alias,operation,arguments):
            self.assertEqual((alias,operation,arguments['kind']),('alias','send_media','document'))
            if arguments['stage']=='status':
                self.manager.execute(arguments['job'])
            reply = video.write(self.service,None,BINDING,JID,arguments)
            row, = self.service.workers.transfer_progress.rows()
            self.assertEqual(row['total'], len(data))
            self.assertEqual(row['stage'], {'begin':'receiving', 'chunk':'receiving',
                                            'commit':'dispatching', 'status':'complete'}[arguments['stage']])
            if arguments['stage']=='chunk':
                self.assertEqual(row['current'], reply['structuredContent']['received'])
            return reply
        with patch('video_document_client.time.sleep'):
            receipt = stage_document(call,'alias',io.BytesIO(data),name,'original',checkpoint=lambda h:None,
                                     **({'mime_type':mime} if mime else {}), **options)
        self.assertEqual((receipt,self.count),('receipt',1))
        self.assertFalse(self.pool.jobs)
        self.assertFalse(self.manager.controllers)
        self.assertEqual(self.delivered,(name,mime or 'application/octet-stream',len(data),hashlib.sha256(data).hexdigest()))

    def test_zip(self):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive,'w') as z:
            z.writestr('sample.dat',bytes(video_upload.PAGE_BYTES))
        self.document('bundle.zip',archive.getvalue(),'application/zip')

    def test_extensionless(self):
        self.document('DATA',bytes(range(256)))

    def test_text(self):
        self.document('notes.txt','שלום'.encode(),'text/plain')

    def test_opus_round_trip(self):
        """Return the provider's actual staged bytes through both original-file readers."""
        import secrets
        from named_chat_reads import ApprovedChatReads, CHAT_MEDIA
        recording = (Path(video.__file__).with_name('audio_check_wide.ogg')).read_bytes()
        self.assertTrue(recording.startswith(b'OggS'))
        self.assertIn(b'OpusHead', recording[:64])
        limit = 64 * 1024
        self.capture = self.enterContext(io.BytesIO())
        self.document('voice.ogg', recording, 'audio/ogg', client_limit=limit)
        reader = ApprovedChatReads(None, None, *BINDING[:2], None, lambda _: 'document', None)
        reader._authorized_worker = Mock(return_value=Mock(token='fixture'))
        for parallel in (False, True):
            body = io.BytesIO(self.capture.getvalue())
            body.status = 200
            body.getheader = {'Content-Length':str(len(recording)), 'X-Media-Type':'audio/ogg'}.get
            connection = Mock(sock=None)
            connection.getresponse.return_value = body
            offsets = []
            def read(**args):
                offsets.append(args['byte_offset'])
                response = reader.read_media(CHAT_MEDIA, args, BINDING, JID)
                self.assertEqual(response['structuredContent']['mime_type'], 'audio/ogg')
                return response
            with patch('named_chat_reads.WorkerTextClient.connection', return_value=connection):
                with download_document(read, BINDING[2], 'source', client_limit=limit,
                                       parallel=parallel, transfer_key=secrets.token_hex(32)) as out:
                    self.assertEqual(out.read(), recording)
            self.assertEqual(sorted(offsets), list(range(0, len(recording), limit)))
            self.assertTrue(body.closed and out.closed)
            self.assertIsNone(reader.audio.current)
            connection.getresponse.assert_called_once()

    def test_no_retry_after_commit(self):
        stages, handles = [], []
        def call(alias, operation, arguments):
            stages.append(arguments['stage'])
            return video.write(self.service,None,BINDING,JID,arguments)
        with self.assertRaisesRegex(RuntimeError,'same job status'):
            stage_document(call,'alias',io.BytesIO(b'data'),'file','example',
                           checkpoint=handles.append,status_seconds=0)
        self.assertEqual(stages,['begin','chunk','commit'])
        self.assertEqual(len(handles),1)
        self.assertEqual(self.invoke('status',**handles[0])['state'],'verified')

    def test_invocation_renewal(self):
        from video_document_client import InvocationGuard
        now = 1000
        def renew():
            return dict(content=[dict(type='text',text=json.dumps(dict(epoch=2,expires=now+300)))])
        check = Mock(side_effect=renew)
        guard = InvocationGuard(check,2,now+300,now+1800,clock=lambda:now)
        guard.check('begin')
        for i in range(15):
            now += 40
            guard.check('chunk')
        self.assertEqual(check.call_count,16)
        guard.check('commit')
        self.assertEqual(check.call_count,17)
        now += 301
        with self.assertRaises(RuntimeError):
            guard.check('status')
        self.assertEqual(check.call_count,17)

    def test_stop_during_upload_and_download(self):
        from video_document_client import InvocationGuard
        from audio_transfer import page_response
        ok = dict(structuredContent=dict(epoch=2,expires=1300))
        def guard(steps):
            return InvocationGuard(Mock(side_effect=[ok]*steps+[dict(isError=True)]),2,1200,2800,clock=lambda:1000)
        stages = []
        def write(alias, operation, arguments):
            stages.append(arguments['stage'])
            return video.write(self.service,None,BINDING,JID,arguments)
        with self.assertRaisesRegex(RuntimeError,'renewal unconfirmed'):
            stage_document(write,'alias',io.BytesIO(b'fixture'),'fixture.dat','stop',
                           checkpoint=lambda h:None,client_limit=3,invocation=guard(2))
        self.assertEqual(stages,['begin','chunk'])
        self.assertEqual(self.count,0)
        def page(**args):
            data = b'abcd'
            offset = args['byte_offset']
            meta = dict(source_kind='file',mime_type='application/octet-stream',bytes=4,
                        sha256=hashlib.sha256(data).hexdigest())
            if not offset:
                meta['next_byte_offset'] = 2
            return page_response(meta,data[offset:offset+2],offset)
        for count in (1,2):
            read = Mock(side_effect=page)
            with self.assertRaisesRegex(RuntimeError,'renewal unconfirmed'):
                download_document(read,'alias','mid',client_limit=2,invocation=guard(count))
            self.assertEqual(read.call_count,count)

    def test_parallel_batch_stops_before_next_window(self):
        from video_document_client import InvocationGuard
        from audio_transfer import page_response
        data = b'abcdef'
        for fault in ('stop','token','digest'):
            stopped = threading.Event()
            active = threading.Barrier(3, timeout=5)
            offsets = []
            def renew():
                return dict(isError=stopped.is_set(), structuredContent=dict(epoch=2,expires=1300))
            guard = InvocationGuard(renew,2,1200,2800,clock=lambda:1000)
            def read(**args):
                offset = args['byte_offset']
                offsets.append(offset)
                if offset:
                    self.assertEqual(args['window_id'], 'a'*32)
                    active.wait()
                meta = dict(source_kind='file',mime_type='application/zip',bytes=len(data),
                            sha256=hashlib.sha256(data).hexdigest(),next_byte_offset=offset+1,
                            window_id='a'*32, window_pages=3)
                reply = page_response(meta, data[offset:offset+1], offset)
                if offset == 2:
                    if fault == 'stop':
                        stopped.set()
                    elif fault == 'token':
                        reply['structuredContent']['window_id'] = 'b'*32
                    else:
                        reply['structuredContent']['chunk_sha256'] = '0'*64
                return reply
            with self.assertRaisesRegex(RuntimeError if fault == 'stop' else ValueError,
                                        'renewal unconfirmed|changed download window|Invalid document page'):
                download_document(read,'alias','mid',client_limit=1,invocation=guard,parallel=True)
            self.assertEqual(sorted(offsets),[0,1,2,3])

    def test_invocation_lost_before_commit(self):
        from video_document_client import InvocationGuard
        renew = Mock(side_effect=[dict(structuredContent=dict(epoch=2,expires=1300))]*2+[dict(isError=True)])
        guard = InvocationGuard(renew,2,1200,2800,clock=lambda:1000)
        def call(alias, operation, arguments):
            return video.write(self.service,None,BINDING,JID,arguments)
        with self.assertRaisesRegex(RuntimeError,'renewal unconfirmed'):
            stage_document(call,'alias',io.BytesIO(b'fixture'),'fixture.dat','lease',
                           checkpoint=lambda h:None,invocation=guard)
        self.assertEqual(self.count,0)
        self.assertEqual(self.service.workers.transfer_progress.rows()[0]['stage'],'receiving')

    def test_transfer(self):
        def call(alias,operation,arguments):
            self.assertEqual((alias,operation),('alias','send_media'))
            if arguments['stage']=='status':
                self.manager.execute(arguments['job'])
            return video.write(self.service,None,BINDING,JID,arguments)
        with tempfile.TemporaryFile() as f, patch('video_document_client.time.sleep'):
            f.truncate(SIZE)
            f.write(b'\x00\x00\x00\x18ftypmp42')
            started = time.monotonic()
            receipt = stage_video(call,'alias',f,'clip.mp4','fixture',checkpoint=lambda h:None)
            self.assertEqual((receipt,self.count),('receipt',1))
            print(SIZE, 'bytes verified once in',round(time.monotonic()-started,2),'s')


SIZE = 2273270
if __name__ == '__main__':
    if '--full' in sys.argv:
        sys.argv.remove('--full')
        SIZE = video.MAX_BYTES
    elif '--120' in sys.argv:
        sys.argv.remove('--120')
        SIZE = 120*1024**2
    unittest.main()
