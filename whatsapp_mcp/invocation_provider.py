"""WhatsApp side effects for a single validated invocation, through scoped tools."""
import hashlib
import hmac
import re
import time

from invocation_timing import REACTION_PROOF_TTL_SECONDS, wait_after_reaction

MESSAGE_ID = re.compile(r'[A-Za-z0-9_-]{1,128}')


def mark_thinking(provider, chat, source_id):
    return provider.reaction(chat, source_id, '🤔')


def mark_reply_ready(provider, chat, source_id, *, related=(), before_send=True, emoji="✅"):
    """Space the final text dispatch after the ready reaction for the chat preview."""
    # One shared gap after all markers for the same outgoing message.
    results = [provider.reaction(chat, mid, emoji) for mid in dict.fromkeys((*related, source_id))]
    if before_send and any(result in ('accepted', 'unconfirmed') for result in results):
        # An unconfirmed reaction can still reach WhatsApp. Do not retry it.
        wait_after_reaction()
    return results[-1]


class InvocationProvider:
    def __init__(self, endpoint, reactions=False, reaction_key=None):
        self.endpoint = endpoint
        self.reactions = reactions
        self.reaction_key = reaction_key

    def _call(self, name, arguments):
        if name not in self.endpoint.allowed_tools:
            raise ValueError('Invocation operation unavailable')
        result = self.endpoint.call_tool(name, arguments)
        if result.get('isError'):
            raise RuntimeError('Invocation operation unconfirmed')
        return result.get('structuredContent') or {}

    def verify_send_scope(self, chat, source_id):
        """Check the recipient and source with the account worker before showing typing."""
        if not isinstance(source_id, str) or not MESSAGE_ID.fullmatch(source_id):
            raise ValueError('Invalid invocation source')
        # This fixed internal call still passes through the worker's scoped transport.
        response = self.endpoint.call_tool('check_text_send', dict(chat_ref=chat, canonical_jid=chat, reply_to=source_id))
        if response.get('isError'):
            raise ValueError('Invocation send scope unverified')
        result = response.get('structuredContent') or {}
        if (result.get('allow_send') is not True or result.get('recipient_allowed') is not True
                or result.get('jid') != chat or result.get('reply_chat_jid') != chat
                or result.get('reply_id') != source_id):
            raise ValueError('Invocation send scope unverified')

    def reaction(self, chat, source_id, emoji):
        if not self.reactions or not self.reaction_key:
            return 'disabled'
        if emoji not in ('👀', '🤔', '✅', '❌') or not MESSAGE_ID.fullmatch(source_id):
            raise ValueError('Invalid invocation reaction')
        try:
            expires = int(time.time()) + REACTION_PROOF_TTL_SECONDS
            data = '\0'.join(('invocation-reaction-v1', self.endpoint.ref, chat, source_id, emoji, str(expires)))
            proof = hmac.new(bytes.fromhex(self.reaction_key), data.encode(), hashlib.sha256).hexdigest()
            result = self.endpoint.call_tool('set_invocation_reaction', dict(chat_jid=chat, message_id=source_id,
                                                                    emoji=emoji, expires=expires, proof=proof))
            receipt = result.get('structuredContent') or {}
            if (not result.get('isError') and receipt.get('chat_jid') == chat
                    and receipt.get('message_id') == source_id and receipt.get('removed') is False):
                return 'accepted'
            return 'unconfirmed'
        except Exception:
            # A notice has no authority over the reply. Never retry an uncertain reaction here.
            return 'unconfirmed'

    def typing(self, chat, on):
        self._call('typing', {'chat_jid': chat, 'on': on})

    def send_png(self, chat, caption, image):
        message = self._call('send_media', dict(recipient=chat,kind='image',mime_type='image/png',
                                                path='',source_url='',data=image,caption=caption))
        return self._receipt(chat,message)

    def send(self, chat, text, quote):
        args = {'recipient': chat, 'text': text}
        if quote is not None:
            if not isinstance(quote, str) or not MESSAGE_ID.fullmatch(quote):
                raise ValueError('Invalid source message')
            args['reply_to'] = quote
        message = self._call('send_message', args)
        return self._receipt(chat, message)

    def edit(self, chat, receipt, text):
        if not isinstance(receipt, str) or not MESSAGE_ID.fullmatch(receipt):
            raise ValueError('Invalid acknowledgment receipt')
        message = self._call('edit_message', {'chat_jid': chat, 'message_id': receipt, 'text': text})
        if self._receipt(chat, message) != receipt:
            raise RuntimeError('Invocation edit unconfirmed')
        return receipt

    @staticmethod
    def _receipt(chat, message):
        identifier = message.get('id')
        if (message.get('chat_jid') != chat or message.get('from_me') is not True
                or not isinstance(identifier, str) or not MESSAGE_ID.fullmatch(identifier)):
            raise RuntimeError('Invocation message receipt unconfirmed')
        return identifier
