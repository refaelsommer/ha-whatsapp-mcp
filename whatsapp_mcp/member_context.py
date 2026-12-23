"""Read and validate bounded WhatsApp worker responses for a member invocation."""
from subprocess import SubprocessError

import member_contract as contract
from invocation_provider import MESSAGE_ID


def _content(result):
    if isinstance(result, dict) and not result.get('isError'):
        value = result.get('structuredContent')
        if isinstance(value, dict):
            return value
    return {}


def _read_messages(endpoint, chat, message, before):
    if 'message_context' not in endpoint.allowed_tools:
        raise ValueError('Member source read unavailable')
    result = endpoint.call_tool('message_context', dict(chat_jid=chat, message_id=message, before=before, after=0))
    context = _content(result)
    messages = context.get('messages')
    index = context.get('target_index')
    if (context.get('chat_jid') != chat or not isinstance(messages, list)
            or not 1 <= len(messages) <= before + 1 or type(index) is not int or index != len(messages) - 1
            or any(not isinstance(row, dict) or row.get('chat_jid') != chat for row in messages)
            or messages[index].get('id') != message):
        raise ValueError('Member source read unavailable')
    return messages


def verify_chat_read(endpoint, chat, message, actor, before, include_quote, *, include_target=False):
    if chat.endswith('@g.us'):
        if 'group_info' not in endpoint.allowed_tools:
            raise ValueError('Member roster unavailable')
        result = endpoint.call_tool('group_info', dict(chat_jid=chat))
        group = _content(result).get('group')
        if (not isinstance(group, dict) or group.get('jid') != chat
                or not isinstance(group.get('members'), list)
                or not any(isinstance(person, dict) and person.get('jid') == actor for person in group['members'])):
            raise ValueError('Member no longer verified in this group')
    elif actor != chat:
        raise ValueError('Private chat contact changed')

    messages = _read_messages(endpoint, chat, message, before)
    if include_quote:
        return quoted_message(endpoint, chat, messages[-1].get('reply_to'))
    return messages if include_target else messages[:-1]


def quoted_message(endpoint, chat, ref):
    if not ref:
        return None
    missing = dict(status='unavailable')
    if not isinstance(ref, str) or not MESSAGE_ID.fullmatch(ref):
        return missing
    missing['message_id'] = ref
    try:
        row, = _read_messages(endpoint, chat, ref, 0)
    except (OSError, RuntimeError, ValueError, SubprocessError):
        return missing
    if row.get('deleted') or row.get('revoked'):
        return missing
    quote = dict(message_id=ref, status='available')
    if isinstance(row.get('sender_name'), str):
        quote['sender_name'] = row['sender_name'][:contract.MAX_SENDER_NAME_CHARS]
    if isinstance(row.get('media_type'), str) and row['media_type']:
        quote['media_type'] = row['media_type'][:contract.MAX_MEDIA_TYPE_CHARS]
    if isinstance(row.get('text'), str) and row['text']:
        quote['text'] = row['text'][:contract.MAX_QUOTE_TEXT_CHARS]
        if len(row['text']) > contract.MAX_QUOTE_TEXT_CHARS:
            quote['text_truncated'] = True
    return quote
