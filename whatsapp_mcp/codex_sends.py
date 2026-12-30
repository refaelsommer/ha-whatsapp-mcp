"""A separate credential exposes only operator-bound plain-text destinations."""
import runtime_config
import hashlib
import hmac
import re
import secrets
import time

from chat_payloads import MAX_TEXT_LENGTH
from accounts import SLOTS
from scoped_client import NativeScopedClient


class WorkerTextClient(NativeScopedClient):
    path = '/mcp'
    standing_text_key = ''

    def _call_headers(self, params):
        # Private transport only. The caller cannot supply headers via tool arguments.
        operation = params.get('name')
        if not runtime_config.GROUP_WRITES_ENABLED and operation in runtime_config.GROUP_WRITE_OPS:
            raise ValueError(runtime_config.GROUP_STOP)
        if not self.standing_text_key or operation not in ('send_message', 'send_media', 'send_poll', 'typing',
                'edit_message', 'delete_message', 'react', 'get_profile_picture', 'create_group', 'add_group_members'):
            return {}
        fields = params['arguments']
        stamp, nonce = str(int(time.time())), secrets.token_hex(16)
        target = ('recipient' if operation in ('send_message', 'send_media', 'send_poll') else
                  'jid' if operation == 'get_profile_picture' else 'chat_jid')
        parts = (operation, self.ref, stamp, nonce, fields['participants'][0] if operation == 'create_group' else fields[target])
        header = 'X-HA-Standing-Action'
        if operation == 'create_group':
            parts += (fields['name'], *fields['participants'][1:])
        elif operation == 'add_group_members':
            parts += tuple(fields['participants'])
        elif operation == 'send_message':
            header = 'X-HA-Standing-Text'
            parts += (fields.get('reply_to', ''), fields['text'])
        elif operation == 'send_media':
            if not fields.get('data') or fields.get('path') or fields.get('source_url') or 'stage' in fields:
                raise ValueError('Standing inline media requires data alone as its source')
            header = 'X-HA-Standing-Media'
            parts += (fields['kind'], fields.get('mime_type', ''), fields.get('file_name', ''),
                      fields.get('caption', ''), hashlib.sha256(fields['data'].encode('ascii')).hexdigest())
        elif operation == 'send_poll':
            parts += (fields['question'], str(fields.get('multiple', False)).lower(), *fields['options'])
        elif operation in ('typing', 'get_profile_picture'):
            parts += (str(fields.get('preview', False) if operation == 'get_profile_picture' else fields['on']).lower(),)
        else:
            parts += (fields['message_id'],)
            if operation != 'delete_message':
                parts += (fields['emoji' if operation == 'react' else 'text'],)
        if any(not isinstance(value, str) or '\0' in value for value in parts):
            raise ValueError('Invalid standing write destination or metadata')
        mac = hmac.digest(bytes.fromhex(self.standing_text_key), '\0'.join(parts).encode(), 'sha256')
        return {header: f'{stamp}.{nonce}.{mac.hex()}'}



class CodexSends:
    def __init__(self, workers, grants):
        if not isinstance(grants, dict) or not grants:
            raise ValueError('Codex destinations required')
        self.workers = workers
        self.routes = {}
        for ref, grant in grants.items():
            if ref not in SLOTS or ref == 'person-b' or not isinstance(grant, dict) or set(grant) != {'generation', 'recipients'}:
                raise ValueError('Invalid Codex account binding')
            generation, recipients = grant['generation'], grant['recipients']
            if not isinstance(generation, str) or not generation or not isinstance(recipients, list) or not recipients:
                raise ValueError('Invalid Codex recipient grant')
            profile = workers.profiles.get(ref, {})
            for jid in recipients:
                if (not isinstance(jid, str) or not re.fullmatch(r'[0-9]+(?:-[0-9]+)?@(?:g\.us|s\.whatsapp\.net)', jid)
                        or jid not in profile.get('send_recipients', [])):
                    raise ValueError('Recipient requires an existing worker send grant')
            self.routes[ref.replace('-', '_') + '__send_message'] = ref, generation, tuple(recipients)

    def active(self, ref, generation):
        return self.workers.accounts.generation(ref) == generation and ref not in self.workers.accounts.deleting()

    def list_tools(self):
        return [dict(name=name, description='Send a plain text message to an operator-approved Codex recipient.',
                     inputSchema=dict(type='object', properties=dict(
                         recipient=dict(type='string', enum=list(recipients)), text=dict(type='string', minLength=1, maxLength=MAX_TEXT_LENGTH)),
                         required=['recipient','text'], additionalProperties=False))
                for name, (ref,generation,recipients) in self.routes.items() if self.active(ref,generation)]

    def call_tool(self, name, args):
        if not isinstance(name, str) or name not in self.routes or not isinstance(args, dict) or set(args) != {'recipient','text'}:
            raise ValueError('Codex send outside approved scope')
        ref, generation, recipients = self.routes[name]
        if args['recipient'] not in recipients or not isinstance(args['text'],str) or not args['text'].strip() or len(args['text']) > MAX_TEXT_LENGTH:
            raise ValueError('Codex send outside approved scope')
        with self.workers.account_locks[ref]:
            worker = self.workers.running.get(ref)
            if not self.active(ref,generation) or worker is None or worker.process.poll() is not None:
                raise ValueError('Codex account unavailable')
            result = WorkerTextClient(ref,worker.token).request('tools/call',dict(name='send_message',arguments=args))
            return result
