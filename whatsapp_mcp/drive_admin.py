"""Handle the administrator-only Supervisor stdin cancellation command."""
import http.client
import json
import socket
import sys

from accounts import SLOTS
from cloud_catalog import AccountEndpoint
from drive_jobs import JOB_SCHEMA_PATTERN, valid_job

CANCEL_TIMEOUT_SECONDS = 180
MAX_RESPONSE_BYTES = 8192


def listen():
    for line in sys.stdin:
        try:
            command = json.loads(line)
            if not isinstance(command, dict) or set(command) != {'operation','account','job'}:
                continue
            ref, job = command['account'], command['job']
            if command['operation'] != 'drive_cancel' or ref not in SLOTS or not valid_job(job):
                continue
            result = cancel(ref, job)
            print(json.dumps({'operation':'drive_cancel','account':ref,**result}),flush=True)
        except (ValueError,TypeError,OSError,http.client.HTTPException):
            print('Drive cancellation unconfirmed; inspect job status.',flush=True)


def cancel(ref, job):
    if ref not in SLOTS or not valid_job(job):
        raise ValueError('Invalid account or Drive job')
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(CANCEL_TIMEOUT_SECONDS)
        sock.connect(f'/data/account-config/{ref}/cloud-media/rpc.sock')
        conn = http.client.HTTPConnection('localhost')
        conn.sock = sock
        conn.request('POST','/v2/call',json.dumps({'tool':'drive_cancel','arguments':{'job':job}}),
                     {'Content-Type':'application/json'})
        with conn.getresponse() as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            if response.status != 200 or len(raw) > MAX_RESPONSE_BYTES:
                raise ValueError('Drive cancellation unconfirmed. Check drive_status for this job.')
            envelope = json.loads(raw)
            result = envelope.get('result') if isinstance(envelope, dict) else None
            if not isinstance(result, dict) or result.get('job') != job or result.get('drive_state') != 'cancelled_deleted':
                raise ValueError('Drive cancellation unconfirmed. Check drive_status for this job.')
            return {field:result.get(field) for field in ('job','drive_state','media_state','receipt')}


REQUIRED = {'drive_begin','drive_commit','drive_status'}
TOOL = dict(name='drive_cancel', description='Cancel one unwanted uncommitted upload on this account and delete its staged Drive file. Pass the job ID from drive_begin. Confirm cancelled_deleted. After an uncertain result check drive_status before retrying the same job. Cannot retract delivered messages.',
            inputSchema=dict(type='object',required=['job'],additionalProperties=False,
                             properties=dict(job=dict(type='string',pattern=JOB_SCHEMA_PATTERN))))


def bind(endpoint, accounts):
    generation = accounts.generation(endpoint.ref)

    def discover():
        entries = endpoint.list_tools()
        return [*entries, TOOL] if REQUIRED <= {t['name'] for t in entries} else entries

    def call(name, args):
        if name != 'drive_cancel':
            return endpoint.call_tool(name,args)
        if (not generation or generation != accounts.generation(endpoint.ref) or endpoint.ref in accounts.deleting()
                or set(args) != {'job'} or not valid_job(args['job'])):
            raise ValueError('Invalid account or Drive job')
        # Require the same scoped worker to recognize the job before touching staging.
        preflight = endpoint.call_tool('drive_status',args)
        if preflight.get('isError') or preflight.get('structuredContent',{}).get('job') != args['job']:
            raise ValueError('Drive job unavailable for this account')
        result = cancel(endpoint.ref,args['job'])
        return dict(structuredContent=result,content=[dict(type='text',text=json.dumps(result))])

    return AccountEndpoint(endpoint.ref,endpoint.allowed_tools | {'drive_cancel'},discover,call)
