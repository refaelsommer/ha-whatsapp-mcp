"""Handle the administrator-only Supervisor stdin cancellation command."""
import http.client
import json
import os
import select
import socket
import sys
from io import DEFAULT_BUFFER_SIZE

from accounts import SLOTS
from cloud_catalog import AccountEndpoint
from drive_jobs import JOB_SCHEMA_PATTERN, valid_job
from runtime_config import ADMIN_STDIN_STOP_POLL_SECONDS
from http_response import read_bounded_body

CANCEL_TIMEOUT_SECONDS = 180
MAX_RESPONSE_BYTES = 8192


def _commands(fd, stop):
    # A descriptor can be readable after only part of a line arrives. Reading
    # through TextIOWrapper here could still block shutdown awaiting the rest.
    pending = bytearray()
    while not stop.is_set():
        if not select.select([fd], [], [], ADMIN_STDIN_STOP_POLL_SECONDS)[0]:
            continue
        chunk = os.read(fd, DEFAULT_BUFFER_SIZE)
        if not chunk:
            if pending and not stop.is_set():
                yield pending
            return
        lines = chunk.split(b'\n')
        for fragment in lines[:-1]:
            if stop.is_set():
                return
            pending.extend(fragment)
            yield pending
            pending.clear()
        pending.extend(lines[-1])


def listen(stop, stream=None):
    fd = (sys.stdin if stream is None else stream).fileno()
    for line in _commands(fd, stop):
        try:
            command = json.loads(line.decode('utf-8'))
            if not isinstance(command, dict) or set(command) != {'operation','account','job'}:
                continue
            ref, job = command['account'], command['job']
            if command['operation'] != 'drive_cancel' or ref not in SLOTS or not valid_job(job):
                continue
            result = cancel(ref, job)
            print(json.dumps({'operation':'drive_cancel','account':ref,**result}),flush=True)
        except (ValueError,TypeError,RecursionError,OSError,http.client.HTTPException):
            print('Drive cancellation unconfirmed; inspect job status.',flush=True)


def cancel(ref, job):
    if ref not in SLOTS or not valid_job(job):
        raise ValueError('Invalid account or Drive job')
    result = media_call(ref, 'drive_cancel', {'job': job})
    if result.get('job') != job or result.get('drive_state') != 'cancelled_deleted':
        raise ValueError('Drive cancellation unconfirmed. Check drive_status for this job.')
    return {field:result.get(field) for field in ('job','drive_state','media_state','receipt')}


def media_call(ref, tool, arguments):
    if ref not in SLOTS or tool not in ('drive_cancel','approved_media_begin','media_upload_chunk','media_commit','media_status','media_cancel'):
        raise ValueError('Invalid coordinator operation')
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(CANCEL_TIMEOUT_SECONDS)
        sock.connect(f'/data/account-config/{ref}/cloud-media/rpc.sock')
        conn = http.client.HTTPConnection('localhost')
        conn.sock = sock
        conn.request('POST','/v2/call',json.dumps({'tool':tool,'arguments':arguments}),
                     {'Content-Type':'application/json'})
        with conn.getresponse() as response:
            if response.status == 400 and tool != 'drive_cancel':
                raise PermissionError('Media request denied')
            if response.status != 200:
                raise ValueError('Media coordinator response unavailable')
            envelope = json.loads(read_bounded_body(response, MAX_RESPONSE_BYTES))
            result = envelope.get('result') if isinstance(envelope, dict) else None
            if not isinstance(result, dict):
                raise ValueError('Invalid media response')
            return result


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
