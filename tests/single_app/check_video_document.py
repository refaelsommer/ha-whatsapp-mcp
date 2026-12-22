"""Synthetic end-to-end staging through the real private socket and a receipt stub."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/x) for x in ('whatsapp_mcp', 'clients', 'candidates')]
import drive_admin
import video_document as video
from media_admission import MediaAdmissionPolicy
from media_ledger import MediaLedger
from media_manager import MediaManager
from media_payload import PayloadPool
from media_rpc import MediaSocket
from video_document_client import stage_video

JID = '12345@g.us'
BINDING = ('person-a','gen','alias')
NOW = int(time.time())


class Test(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        policy = MediaAdmissionPolicy('person-a','ok',(JID,),NOW-60,NOW+7200,video.MAX_BYTES,1,3600)
        ledger = MediaLedger(root/'ledger')
        self.addCleanup(ledger.close)
        pool = PayloadPool(root, video.MAX_BYTES)
        self.addCleanup(pool.close)
        provider = Mock(requires_dispatch_identity=False)
        provider.preflight.return_value = True
        self.count = 0
        def send(grant, read):
            digest = hashlib.sha256()
            off = 0
            while off < grant.size:
                part = read(off, video.CHUNK_BYTES)
                digest.update(part['data'])
                off = part['next_offset']
            self.assertEqual((off,digest.hexdigest()),(grant.size,grant.sha256))
            self.count += 1
            return 'receipt'
        provider.send.side_effect = send
        self.manager = MediaManager(policy,ledger,pool,provider)
        listener = MediaSocket(root/'rpc.sock', self.manager, protocol='v2')
        listener.start()
        self.addCleanup(listener.close)
        self.service = Mock(ref='person-a',generation='gen')
        self.service.endpoint.allowed_tools = video.REQUIRED
        worker = self.service.workers.running.get.return_value
        worker.process.poll.return_value = worker.media.poll.return_value = None
        grants = [dict(tool=op,starts_at='2020-01-01T00:00:00Z',expires_at='9999-01-01T00:00:00Z',
                       argument_scope='constrained' if op in ('send_media','drive_begin') else 'all_arguments',
                       arguments={'recipient':[JID]}) for op in video.REQUIRED]
        self.service.profile = dict(token='test',policy=json.dumps(dict(grants=grants)))
        import socket
        connect = socket.socket.connect
        self.enterContext(patch.object(socket.socket,'connect',lambda s, addr: connect(s,str(root/'rpc.sock'))))
        self.revoked = self.enterContext(patch('legacy_permissions.blocked',return_value=False))

    def invoke(self, stage, **args):
        return video.write(self.service,None,BINDING,JID,dict(kind='document',stage=stage,**args))['structuredContent']

    def test_denials(self):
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
        self.assertEqual(self.invoke('cancel',**handle)['state'],'cancelled')
        self.assertEqual(self.count,0)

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
