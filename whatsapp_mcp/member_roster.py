"""Account-bound archive and group roster reads used by member approval and response flows."""
from http.client import HTTPException
import re
import subprocess

import archive_client

PERSON = re.compile(r'[0-9]+@(?:s\.whatsapp\.net|lid)')
GROUP = re.compile(r'[0-9]+(?:-[0-9]+)?@g\.us')


ROSTER_TRANSPORT_ERRORS = (OSError, RuntimeError, HTTPException, subprocess.SubprocessError)


class MemberRoster:
    def __init__(self, storage, query=archive_client.query):
        self.storage = storage
        self.query = query

    def archive(self, ref, **args):
        return self.query(self.storage, ref, args, timeout=archive_client.PICKER_TIMEOUT_SECONDS)

    def search(self, ref, query):
        rows = self.archive(ref, operation='member_picker_search', query=query)
        if not isinstance(rows, list):
            raise ValueError('Chat search unavailable')
        for row in rows:
            if not isinstance(row, (list, tuple)) or len(row) != 2:
                raise ValueError('Chat search unavailable')
            jid, label = row
            if (not isinstance(jid, str) or not (GROUP.fullmatch(jid) or PERSON.fullmatch(jid))
                    or not isinstance(label, str)):
                raise ValueError('Chat search unavailable')
        return rows

    def members(self, ref, chat, catalog):
        if not (GROUP.fullmatch(chat) or PERSON.fullmatch(chat)):
            raise ValueError('Invalid chat')
        identity = self.archive(ref, operation='member_picker_identity',jid=chat)
        if not isinstance(identity, dict):
            raise ValueError('Chat unavailable')
        label, owners = identity.get('label'), identity.get('owners')
        if not isinstance(label, str) or not label or not isinstance(owners, list) or not owners or chat in owners:
            raise ValueError('Chat unavailable')
        if not all(isinstance(owner, str) and PERSON.fullmatch(owner) for owner in owners):
            raise ValueError('Chat unavailable')
        if PERSON.fullmatch(chat):
            return label, {chat:label}
        endpoint = catalog.endpoints.get(ref) if catalog else None
        if endpoint is None or 'group_info' not in endpoint.allowed_tools:
            raise ValueError('Group roster unavailable')
        response = endpoint.call_tool('group_info', {'chat_jid':chat})
        content = response.get('structuredContent') if isinstance(response, dict) else None
        group = content.get('group') if isinstance(content, dict) else None
        if not isinstance(group, dict) or response.get('isError') or group.get('jid') != chat:
            raise ValueError('Group roster unavailable')
        entries = group.get('members')
        if not isinstance(entries, list):
            raise ValueError('Group roster unavailable')
        members = {}
        for entry in entries:
            jid = entry.get('jid') if isinstance(entry, dict) else None
            if not isinstance(jid, str):
                raise ValueError('Group roster unavailable')
            if PERSON.fullmatch(jid) and jid not in owners:
                label_or_jid = entry.get('name') or jid
                if not isinstance(label_or_jid, str):
                    raise ValueError('Group roster unavailable')
                members[jid] = label_or_jid
        if not members:
            raise ValueError('Group roster unavailable')
        return label,members
