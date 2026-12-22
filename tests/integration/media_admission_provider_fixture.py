"""Python-to-Go private v2 fixture; Go injects a fake WhatsApp backend."""
from dataclasses import replace
import base64
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'candidates'))
from media_admission import MediaAdmissionPolicy
from media_manager import MediaManager
from media_ledger import MediaLedger, TransferError
from media_payload import PayloadPool
from media_provider import AdmissionWhatsAppProvider, _UnixHTTP
from media_service import MediaService

value = json.load(sys.stdin)
value['recipients'] = tuple(value['recipients'])
policy = MediaAdmissionPolicy(**value)
provider = AdmissionWhatsAppProvider(sys.argv[1], policy)
with tempfile.TemporaryDirectory() as root:
    ledger = MediaLedger(Path(root)/'ledger')
    pool = PayloadPool(root, 2000000, reserve=0)
    try:
        manager = MediaManager(policy, ledger, pool, provider)
        for index, data in enumerate((b'first file', bytes(range(256))*2048)):
            declaration = dict(request_key='file_'+str(index), recipient=policy.recipients[0],
                               filename='fixture.bin', mime_type='application/octet-stream',
                               caption=(policy.caption_prefix+' שלום <>&\u2028' if index == 0 else
                                        policy.caption_prefix+'\x01'*(2048-len(policy.caption_prefix.encode()))), size=len(data),
                               sha256=hashlib.sha256(data).hexdigest())
            first = manager.begin(declaration)
            assert manager.begin(declaration) == first
            job = first['job']
            for offset in range(0, len(data), 262144):
                part = data[offset:offset+262144]
                manager.upload(job, offset, part, hashlib.sha256(part).hexdigest())
            assert manager.commit(job)['state'] == 'verified'
            grant = manager.controllers[job].grant
            assert ledger.dispatch_identity(policy.account, job, grant.fingerprint()) is None
            result = manager.execute(job)
            assert result['state'] == 'succeeded'
            assert result['receipt'] == ledger.dispatch_identity(policy.account, job, grant.fingerprint())
            assert manager.execute(job) == result
            assert manager.begin(declaration)['job'] == job
            assert not manager.controllers
        assert not pool.jobs
        # A policy mismatch fails before the fake backend even sees a send.
        wrong = AdmissionWhatsAppProvider(sys.argv[1], replace(policy, approval='other'))
        _, grant = ledger.begin_admitted(policy, dict(declaration, request_key='mismatch'))
        try:
            wrong.preflight(grant)
        except TransferError:
            pass
        else:
            raise AssertionError('mismatched provider policy accepted')
    finally:
        pool.close()
        ledger.close()

# Exercise the actual lifecycle, v2 RPC listener and background worker too.
root = Path(sys.argv[1]).parent
service = MediaService(root, policy, 2000000, reserve=0, protocol='v2')
def call(tool, arguments):
    connection = _UnixHTTP(root/'rpc.sock', 3)
    try:
        connection.request('POST', '/v2/call', json.dumps({'tool':tool, 'arguments':arguments}),
                           {'Content-Type':'application/json'})
        response = connection.getresponse()
        result = json.loads(response.read())
        assert response.status == 200
        return result['result']
    finally:
        connection.close()
try:
    service.start()
    assert service.healthy
    data = b'service fixture'
    declaration = dict(request_key='service', recipient=policy.recipients[0], filename='service.txt',
                       mime_type='text/plain', caption=policy.caption_prefix, size=len(data),
                       sha256=hashlib.sha256(data).hexdigest())
    job = call('media_begin', declaration)['job']
    call('media_upload_chunk', dict(job=job, offset=0, data_base64=base64.b64encode(data).decode(), sha256=declaration['sha256']))
    assert call('media_commit', {'job':job})['state'] in ('verified', 'succeeded')
    deadline = time.monotonic()+5
    while True:
        status = call('media_status', {'job':job})
        if status['state'] == 'succeeded': break
        assert time.monotonic() < deadline
        time.sleep(0.01)
    assert call('media_begin', declaration)['job'] == job
    assert not service.payloads.jobs
    # The app registry is the only root process in production. Exercise real
    # SO_PEERCRED in Linux root CI and model that peer in unprivileged builds.
    from contextlib import nullcontext
    peer = (nullcontext() if sys.platform == 'linux' and os.geteuid() == 0
            else patch('media_rpc._trusted_peer', return_value=True))
    with peer:
        data = b'standing service fixture'
        target = '31600000092@s.whatsapp.net'
        assert target not in policy.recipients
        declaration = dict(declaration, request_key='standing', recipient=target, size=len(data),
                           sha256=hashlib.sha256(data).hexdigest())
        job = call('approved_media_begin', declaration)['job']
        call('media_upload_chunk', dict(job=job, offset=0, data_base64=base64.b64encode(data).decode(),
                                        sha256=declaration['sha256']))
        call('media_commit', {'job':job})
        deadline = time.monotonic()+5
        while True:
            status = call('media_status', {'job':job})
            if status['state'] == 'succeeded': break
            assert status['state'] in ('verified', 'dispatching') and time.monotonic() < deadline, status['state']
            time.sleep(0.01)
        assert status['receipt'] and not service.payloads.jobs
finally:
    assert service.close(timeout=5)
assert not (root/'rpc.sock').exists()
