"""Handle the administrator-only Supervisor stdin cancellation command."""
import http.client
import json
import re
import socket
import sys

from accounts import SLOTS


def listen():
    for line in sys.stdin:
        try:
            command = json.loads(line)
            if not isinstance(command, dict) or set(command) != {'operation','account','job'}:
                continue
            ref, job = command['account'], command['job']
            if command['operation'] != 'drive_cancel' or ref not in SLOTS or not re.fullmatch('media_[a-f0-9]{32}',job):
                continue
            # The worker accepts account-local calls only. Never forward arbitrary tools.
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(180)
                sock.connect(f'/data/account-config/{ref}/cloud-media/rpc.sock')
                conn = http.client.HTTPConnection('localhost')
                conn.sock = sock
                conn.request('POST','/v2/call',json.dumps({'tool':'drive_cancel','arguments':{'job':job}}),
                             {'Content-Type':'application/json'})
                with conn.getresponse() as response:
                    result = json.loads(response.read(8192)).get('result',{})
                    print(json.dumps({'operation':'drive_cancel','account':ref,'job':job,
                                      'drive_state':result.get('drive_state'),'media_state':result.get('media_state'),
                                      'status':response.status}),flush=True)
        except (ValueError,TypeError,OSError,http.client.HTTPException):
            print('Drive cancellation unconfirmed; inspect job status.',flush=True)
