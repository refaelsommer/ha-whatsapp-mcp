"""Stable account-local aliases used by named-chat and invocation routes."""
import hashlib
import hmac
import json
import re


CHAT = re.compile(r'(?:[0-9]+(?:-[0-9]+)?@g\.us|[0-9]+@(?:lid|s\.whatsapp\.net))')
ALIAS = r'CHAT_[0-9a-f]{32}'


def alias_for_chat(token, ref, generation, jid):
    # Existing grants and backups depend on the original JSON encoding, including spaces.
    binding = json.dumps([ref, generation, jid]).encode()
    return 'CHAT_' + hmac.new(token.encode(), binding, hashlib.sha256).hexdigest()[:32]
