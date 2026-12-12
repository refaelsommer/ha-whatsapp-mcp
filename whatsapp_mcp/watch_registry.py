"""Validate chat aliases and persist the account's automatic watches before publication."""
import json
import os
from pathlib import Path
import re
import secrets
import tempfile

from backup_files import sync_directory
from config_json import unique_fields

MAX_SIGNAL_BATCH = 200
CHAT_PATTERN = re.compile(r"[0-9]+(?:-[0-9]+)?@(?:s\.whatsapp\.net|g\.us)")


def validated_watches(jid, mapping, limit):
    watches = {"ORTAL": jid} if jid else {}
    if not isinstance(mapping, dict) or (limit is not None and len(mapping) + len(watches) > limit):
        raise ValueError("Invalid watch map")
    for alias, chat in mapping.items():
        if alias in watches or not isinstance(alias, str) or not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,31}", alias):
            raise ValueError("Invalid watch alias")
        watches[alias] = chat
    if any(not isinstance(chat, str) or not CHAT_PATTERN.fullmatch(chat) for chat in watches.values()):
        raise ValueError("Invalid watch chat")
    if len(set(watches.values())) != len(watches):
        raise ValueError("Duplicate watch chat")
    return watches


def parse_watches(jid, extra, limit=MAX_SIGNAL_BATCH):
    mapping = json.loads(extra, object_pairs_hook=unique_fields) if extra else {}
    return validated_watches(jid, mapping, limit)


def decode_registered_watches(raw):
    return validated_watches("", json.loads(raw, object_pairs_hook=unique_fields), limit=None)


def merge_watches(manual, automatic):
    for alias, chat in automatic.items():
        if manual.get(alias, chat) != chat:
            raise ValueError("Review overlapping manual and registered aliases")
    manual_chats = set(manual.values())
    merged = {alias: chat for alias, chat in automatic.items() if chat not in manual_chats}
    merged.update(manual)
    return merged


class WatchRegistry:
    """Manual watches plus durable automatic watches, private to this account."""
    def __init__(self, watches, path, owner=None):
        self.path = Path(path)
        self.owner = owner
        try:
            self.automatic = decode_registered_watches(self.path.read_bytes())
            # Settle a prior rename before allowing the fast registration path.
            sync_directory(self.path.parent)
        except FileNotFoundError:
            self.automatic = {}
        merged = merge_watches(watches, self.automatic)
        self.invoked_chats = set(self.automatic.values())
        self.lookup = {chat: alias for alias, chat in merged.items()}

    def register(self, chat):
        if chat in self.invoked_chats:
            return self.lookup[chat]
        if not CHAT_PATTERN.fullmatch(chat):
            raise ValueError("Invalid watch chat")
        used = set(self.lookup.values()) | set(self.automatic)
        alias = self.lookup.get(chat)
        if alias is None:
            alias = "AUTO_" + secrets.token_hex(12).upper()
            while alias in used:
                alias = "AUTO_" + secrets.token_hex(12).upper()
        updated = {**self.automatic, alias: chat}
        # Commit to persistent /data before publishing or activating the new tag.
        fd, temporary = tempfile.mkstemp(prefix=".slack-watches-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w") as stream:
                if self.owner is not None:
                    os.fchown(stream.fileno(), *self.owner)
                json.dump(updated, stream, sort_keys=True)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
            # The mapping must survive restart before its alias reaches Slack.
            sync_directory(self.path.parent)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        self.automatic = updated
        self.invoked_chats.add(chat)
        self.lookup[chat] = alias
        return alias
