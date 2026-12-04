"""Synthetic Python-worker-to-Go-provider fixture; no live WhatsApp."""
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'candidates'))
from media_controller import MediaGrant
from media_provider import LocalWhatsAppProvider

grant=MediaGrant(**json.load(sys.stdin))
data=bytes(range(256))*2048
assert len(data)==grant.size and hashlib.sha256(data).hexdigest()==grant.sha256
provider=LocalWhatsAppProvider(sys.argv[1])
assert provider.preflight(grant)
def read_chunk(offset,limit):
    chunk=data[offset:offset+limit]
    return dict(data=chunk,sha256=hashlib.sha256(chunk).hexdigest(),
                next_offset=offset+len(chunk),eof=offset+len(chunk)==len(data))
assert provider.send(grant,read_chunk)=='fixture_receipt'
print('PASS: streamed fixture and verified receipt',flush=True)
