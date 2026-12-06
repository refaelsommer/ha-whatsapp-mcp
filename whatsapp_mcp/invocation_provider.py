"""WhatsApp side effects for a single validated invocation, through scoped tools."""
import re


THINKING = {'en': '🤖 Thinking…', 'he': '🤖 חושב…'}
MESSAGE_ID = re.compile(r'[A-Za-z0-9_-]{1,128}')


class InvocationProvider:
    def __init__(self, endpoint):
        self.endpoint = endpoint

    def _call(self, name, arguments):
        if name not in self.endpoint.allowed_tools:
            raise ValueError('Invocation operation unavailable')
        result = self.endpoint.call_tool(name, arguments)
        if result.get('isError'):
            raise RuntimeError('Invocation operation unconfirmed')
        return result.get('structuredContent') or {}

    def typing(self, chat, on):
        self._call('typing', {'chat_jid': chat, 'on': on})

    def send(self, chat, text, quote):
        args = {'recipient': chat, 'text': text}
        if quote is not None:
            if not isinstance(quote, str) or not MESSAGE_ID.fullmatch(quote):
                raise ValueError('Invalid source message')
            args['reply_to'] = quote
        message = self._call('send_message', args)
        return self._receipt(chat, message)

    def acknowledge(self, chat, language, quote):
        if language not in THINKING:
            raise ValueError('Unsupported acknowledgment language')
        return self.send(chat, THINKING[language], quote)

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
