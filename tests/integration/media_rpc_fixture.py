"""Synthetic coordinator for Go-to-Python integration. Never contacts WhatsApp."""
import hashlib
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'candidates'))
from media_controller import MediaController, MediaGrant
from media_ledger import MediaLedger
from media_payload import PayloadPool
from media_rpc import MediaSocket

root=Path(sys.argv[1]); now=int(time.time()); data=b'bridge fixture'
class NoProvider:
    def preflight(self, grant): raise AssertionError('No provider allowed')
ledger=MediaLedger(root/'ledger')
pool=PayloadPool(root,1000000,reserve=0)
grant=MediaGrant('person-a','fixture','31600000001@s.whatsapp.net','fixture.bin',
                 'application/octet-stream','',len(data),hashlib.sha256(data).hexdigest(),now-1,now+300)
listener=MediaSocket(root/'rpc.sock',MediaController(grant,ledger,pool,NoProvider()))
try:
    listener.start(); print('ready',flush=True); sys.stdin.read()
finally:
    listener.close(); pool.close(); ledger.close()
