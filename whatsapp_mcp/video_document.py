"""Standing account writes of original documents via the private v2 coordinator."""
import hmac
import base64
import hashlib
import video_upload
from transfer_progress import cancellation_result
import http.client
import json
import re
import time

from chat_payloads import result
from cloud_catalog import all_chats_binding, cross_account_call, requesting_only
import drive_admin
from drive_jobs import valid_job
import legacy_permissions
from drive_jobs import MAX_UPLOAD_BYTES as MAX_BYTES

CHUNK_BYTES = video_upload.BLOCK_BYTES
TOOLS = {'begin': 'media_begin', 'chunk': 'media_upload_chunk', 'commit': 'media_commit',
         'status': 'media_status', 'cancel': 'media_cancel'}
REQUIRED = drive_admin.REQUIRED | {'send_media'}
FIELDS = {'begin': {'request_key', 'filename', 'size', 'sha256', 'caption', 'mime_type'},
          'chunk': {'offset', 'data_base64', 'sha256'}}


def authorized(service, db, jid):
    if (cross_account_call.get() or requesting_only.get() or all_chats_binding.get() is not None
            or not REQUIRED <= service.endpoint.allowed_tools):
        return False
    worker = service.workers.running.get(service.ref)
    if not worker or worker.process.poll() is not None or not getattr(worker, "media", None) or worker.media.poll() is not None:
        return False
    # The coordinator additionally enforces its own immutable recipient, quota and deadline.
    now = time.time()
    approved = set()
    values = dict(recipient=jid, kind='document', path='', source_url='')
    for grant in json.loads(service.profile['policy'])['grants']:
        op = grant['tool']
        if op not in REQUIRED or not legacy_permissions.current(grant, now):
            continue
        if op in ('drive_status', 'drive_commit'):
            if grant.get('argument_scope') == 'all_arguments':
                approved.add(op)
            continue
        constraints = grant.get('arguments', {})
        if (grant.get('argument_scope') == 'constrained' and 'recipient' in constraints
                and all(k in values and values[k] in allowed for k, allowed in constraints.items())
                and not legacy_permissions.blocked(db, service.ref, service.generation, op, 'recipient', jid)):
            approved.add(op)
    return approved == REQUIRED


def write(service, db, binding, jid, fields):
    if not authorized(service, db, jid):
        return result(dict(error_code='VIDEO_DOCUMENT_UNAVAILABLE',
                           reason='Check the direct account, current document and staging grants for this recipient and worker availability.'), True)
    args = dict(fields)
    stage = args.pop('stage', None)
    invalid = result(dict(error_code='INVALID_VIDEO_STAGE',
                          reason=f'Check document size (1–{MAX_BYTES} bytes), stage, proof, offset, canonical base64, SHA-256 and chunk_bytes (max {video_upload.PAGE_BYTES}).'), True)
    if not isinstance(stage, str) or stage not in TOOLS or args.pop('kind', None) != 'document':
        return invalid

    # Keep the original signing domain for existing jobs and idempotency keys.
    def sign(purpose, value):
        data = json.dumps(['original-mp4-v1', purpose, *binding, jid, value]).encode()
        return hmac.digest(service.profile['token'].encode(), data, 'sha256').hex()

    if stage == 'begin':
        if (args.keys() != FIELDS[stage] or type(args['size']) is not int or not 1 <= args['size'] <= MAX_BYTES
                or not isinstance(args['request_key'], str) or not re.fullmatch('[a-zA-Z0-9_-]{1,128}', args['request_key'])):
            return invalid
        from media_controller import valid_display_filename
        mime = args['mime_type']
        if (not isinstance(mime, str) or len(mime) > 255
                or not re.fullmatch(r'[a-z0-9.+-]+/[a-z0-9.+-]+', mime)
                or not valid_display_filename(args['filename'], mime)):
            return result(dict(error_code='INVALID_DOCUMENT_METADATA',
                               reason='Use a simple ASCII filename (1–128 letters, digits, dots, underscores or hyphens, no path or dot entries) and lowercase type/subtype without parameters. For unknown data use application/octet-stream.'), True)
        args.update(recipient=jid, request_key=sign('key', args['request_key']))
    else:
        proof = args.pop('proof', None)
        if (args.keys() != FIELDS.get(stage, set()) | {'job'} or not valid_job(args['job'])
                or not isinstance(proof, str) or not proof.isascii()
                or not hmac.compare_digest(sign('job', args['job']), proof)):
            return invalid
        if stage == 'chunk' and (type(args['offset']) is not int or not 0 <= args['offset'] < MAX_BYTES
                                or not isinstance(args['data_base64'], str)
                                or not 0 < len(args['data_base64']) <= video_upload.MAX_ENCODED
                                or not args['data_base64'].isascii()):
            return invalid
    if 'sha256' in args and (not isinstance(args['sha256'], str) or not re.fullmatch('[0-9a-f]{64}', args['sha256'])):
        return invalid
    if stage == 'begin' and (not isinstance(args['caption'], str) or len(args['caption'].encode()) > 2048):
        return invalid
    progress = getattr(service.workers, 'transfer_progress', None)

    def cancelled(job):
        if progress is not None:
            outcome = progress.cancellation(service.ref, 'upload', (service.generation, job))
            if isinstance(outcome, dict):
                return outcome

    def observe(job, phase, current=None, total=None):
        def cancel():
            reply = drive_admin.media_call(service.ref, 'media_cancel', dict(job=job))
            return reply.get('job') == job and reply.get('state') == 'cancelled'

        if progress is not None:
            progress.update(service.ref, 'upload', (service.generation, job), phase, current, total, cancel=cancel)

    try:
        if stage != 'begin' and (stop := cancelled(args['job'])):
            return stop
        if stage == 'chunk':
            try:
                data = video_upload.decode(args)
            except ValueError:
                return invalid
            end = args['offset'] + len(data)
            if end > MAX_BYTES:
                return invalid
            if len(data) > CHUNK_BYTES:
                status = drive_admin.media_call(service.ref, 'media_status', dict(job=args['job']))
                if stop := cancelled(args['job']):
                    return stop
                if (status.get('job') != args['job'] or status.get('state') != 'receiving'
                        or type(status.get('size')) is not int or end > status['size']):
                    return invalid
            for pos in range(0, len(data), CHUNK_BYTES):
                block = data[pos:pos+CHUNK_BYTES]
                offset = args['offset'] + pos
                part = dict(job=args['job'], offset=offset, data_base64=base64.b64encode(block).decode('ascii'),
                            sha256=hashlib.sha256(block).hexdigest())
                response = drive_admin.media_call(service.ref, TOOLS[stage], part)
                if type(response.get('received')) is not int or not offset+len(block) <= response['received'] <= MAX_BYTES:
                    raise ValueError()
                observe(args['job'], 'receiving', response['received'])
            return cancelled(args['job']) or result(response)
        response = drive_admin.media_call(service.ref, TOOLS[stage], args)
        if not valid_job(response.get('job')) or (stage != 'begin' and response['job'] != args['job']):
            raise ValueError()
        if stop := cancelled(response['job']):
            return stop
        if stage == 'begin':
            response['proof'] = sign('job', response['job'])
            response['chunk_bytes'] = video_upload.PAGE_BYTES
        state = response.get('state')
        if stage == 'cancel' and state == 'cancelled':
            if progress is not None:
                progress.bot_cancelled_upload(service.ref, (service.generation, response['job']))
            return cancellation_result(by_bot=True, **response)
        phase = {'receiving': 'receiving', 'verified': 'dispatching', 'dispatching': 'dispatching',
                 'cancelled': 'failed', 'expired': 'failed', 'interrupted': 'failed',
                 'unknown_outcome': 'unconfirmed'}.get(state)
        if state == 'succeeded':
            phase = 'complete' if response.get('receipt') else 'unconfirmed'
        if phase:
            size = response.get('size')
            observe(response['job'], phase, size if phase in ('dispatching', 'complete') else None, size)
        return result(response)
    except PermissionError:
        if stage != 'begin' and (stop := cancelled(args['job'])):
            return stop
        return result(dict(error_code='VIDEO_STAGE_DENIED',
                           reason='Check recipient policy, active jobs, offset, bytes and SHA-256. Preserve the original intent and reconcile status.'), True)
    except (OSError, ValueError, http.client.HTTPException):
        if stage in ('commit', 'cancel'):
            observe(args['job'], 'unconfirmed')
        return result(dict(error_code='COORDINATOR_UNAVAILABLE', automatic_retry=False,
                           reason='Unconfirmed document stage. Check the same job status. Never repeat a send or replace the request key.'), True)
