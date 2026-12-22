"""Offline authenticated HTTP -> Grok -> named chat -> Unix coordinator -> receipt stub."""
import base64
import hashlib
from http.client import HTTPConnection
import json
import secrets
import statistics
import tempfile
import threading
import time
from unittest.mock import Mock, patch

import check_hosted_catalog as hosted
import check_video_document as fixture
from cloud_listener import CloudServer, Handler
import video_upload

MIB = 1024**2
SIZE = 120*MIB


def run(limit, trial, f, digest, *, filename='test.mp4', mime_type='video/mp4'):
    ref = 'person-a'
    fixture.JID = hosted.CHAT[ref]
    host, local = hosted.HostedCatalog(), fixture.Test()
    host.setUp()
    local.setUp()
    try:
        routes, profiles, approvals, library = host.policy_fixture
        p = profiles[ref]
        policy = json.loads(p['policy'])
        policy['grants'].extend(json.loads(local.service.profile['policy'])['grants'])
        p['policy'] = json.dumps(policy)
        host.workers.running[ref].media = Mock()
        host.workers.running[ref].media.poll.return_value = None
        hosted.chat_permissions.set_account_role(host.accounts, ref, ref, 'write')
        catalog = hosted.configured_catalog(routes, profiles, approvals, library, workers=host.workers)
        catalog.library = library
        runtime = hosted.GrokRuntime(catalog)
        alias = runtime.call_tool('person_a__resolve_chat_by_name',dict(name='Fixture'))['structuredContent']['alias']
        token = secrets.token_hex(32)
        with (CloudServer(0, token, runtime) as server, patch.object(Handler,'trace',lambda *a,**kw:None),
              # Lift both limits only inside this isolated test to reproduce the 10 MiB candidate.
              patch.object(video_upload, 'MAX_ENCODED', 4*((limit+2)//3)),
              patch.object(video_upload, 'MAX_REQUEST', max(MIB, 4*((limit+2)//3)+video_upload.ENVELOPE_BYTES)),
              patch.object(video_upload, 'PAGE_BYTES', limit)):
            thread = threading.Thread(target=server.serve_forever, args=(.01,))
            thread.start()
            try:
                def step(stage, **args):
                    params = dict(name='person_a__write_approved_chat',arguments=dict(alias=alias,
                        operation='send_media',arguments=dict(kind='document',stage=stage,**args)))
                    body = json.dumps(dict(jsonrpc='2.0',method='tools/call',id=1,params=params)).encode()
                    conn = HTTPConnection(*server.server_address, timeout=30)
                    try:
                        conn.request('POST','/mcp',body,{'Authorization':'Bearer '+token,'Content-Type':'application/json'})
                        reply = json.load(conn.getresponse())['result']
                    finally:
                        conn.close()
                    assert not reply.get('isError'), reply.get('structuredContent',{}).get('error_code')
                    return reply['structuredContent']
                begin = step('begin',request_key='synthetic',filename=filename,size=SIZE,sha256=digest,
                             mime_type=mime_type,caption='')
                assert begin['state']=='receiving' and begin['chunk_bytes']==limit
                handle = dict(job=begin['job'],proof=begin['proof'])
                f.seek(0)
                start = time.perf_counter()
                elapsed = []
                for offset in range(0,SIZE,limit):
                    before = time.perf_counter()
                    part = f.read(limit)
                    page = step('chunk',offset=offset,data_base64=base64.b64encode(part).decode('ascii'),
                                sha256=hashlib.sha256(part).hexdigest(),**handle)
                    assert page['received']==offset+len(part) and page['size']==SIZE
                    elapsed.append(time.perf_counter()-before)
                duration = time.perf_counter()-start
                assert step('commit',**handle)['state']=='verified'
                local.manager.execute(handle['job'])
                status = step('status',**handle)
                assert status['receipt']=='receipt' and status['sha256']==digest and local.count==1
                print(trial,limit//1024,len(elapsed),round(duration,3),round(max(elapsed),3),flush=True)
                return duration
            finally:
                server.shutdown()
                thread.join()
    finally:
        local.doCleanups()
        host.doCleanups()


if __name__ == '__main__':
    limits = [256*1024]+[n*MIB for n in (1,2,5,10)]
    times = {limit:[] for limit in limits}
    with tempfile.TemporaryFile() as file:
        sha = hashlib.sha256()
        for i in range(SIZE//MIB):
            data = hashlib.shake_256(str(i).encode()).digest(MIB)
            sha.update(data)
            file.write(data)
        for n, order in enumerate((limits, limits[::-1], limits[2:]+limits[:2])):
            for limit in order:
                times[limit].append(run(limit,n+1,file,sha.hexdigest()))
    print('median seconds by KiB', {k//1024:round(statistics.median(v),3) for k,v in times.items()})
