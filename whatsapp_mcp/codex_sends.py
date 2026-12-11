"""A separate credential exposes only operator-bound plain-text destinations."""
import re

from chat_payloads import MAX_TEXT_LENGTH
from accounts import SLOTS
from scoped_client import NativeScopedClient


class WorkerTextClient(NativeScopedClient):
    path = '/mcp'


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
