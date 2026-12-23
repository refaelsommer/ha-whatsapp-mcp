"""Standing native history reads. No delegated, one-shot or quota grants."""
from contextlib import closing
import re

from accounts import account_is_current
from chat_alias import ALIAS
import chat_permissions
from cloud_catalog import all_chats_binding, cross_account_call, requesting_only
import legacy_permissions


def _denied():
    return PermissionError('Search requires current standing Read or Write on every selected chat.')


def _snapshot(accounts, ref, generation, need_aliases, operations=()):
    with closing(accounts.connect()) as db:
        db.execute('BEGIN')
        if not account_is_current(db, ref, generation):
            raise _denied()
        wide = chat_permissions.account_role(db, ref, generation) in ('read', 'write')
        excluded = set()
        blocked = set()
        for op in ('list_messages', 'search_history', 'search_messages', *operations):
            excluded.update(legacy_permissions.revoked_targets(db, ref, generation, op, 'chat_jid'))
            blocked.update(legacy_permissions.revoked_targets(db, ref, generation, op, 'alias'))
        blocked.update(legacy_permissions.revoked_targets(db, ref, generation, 'named archive read', 'alias'))
        # The direct account role covers future chats. Avoid enumerating the
        # registry on that path unless a specific alias needs resolving.
        if wide and not need_aliases and not blocked:
            return wide, excluded, blocked, {}
        if wide:
            rows = db.execute('SELECT alias,jid FROM named_aliases WHERE account=? AND generation=?',
                              (ref, generation))
        else:
            # Batch equivalent of standing_grant for individual reads only.
            rows = db.execute("""SELECT DISTINCT n.alias,n.jid FROM shared_chat_permissions p
                JOIN named_aliases n USING(account,generation,alias)
                WHERE p.account=? AND p.generation=? AND p.state='approved'
                AND p.operation IN ('read','write')""", (ref, generation))
        return wide, excluded, blocked, dict(rows)


def resolve_scope(accounts, ref, generation, chats, chat_alias, *, archive=None, operations=()):
    """Return deterministic worker restrictions. Resolve again before releasing results."""
    if cross_account_call.get() or requesting_only.get() or all_chats_binding.get() is not None:
        raise _denied()
    if chats is not None and (not isinstance(chats, list) or not chats or any(
            not isinstance(c, str) or not (legacy_permissions.CHAT.fullmatch(c) or re.fullmatch(ALIAS, c))
            for c in chats)):
        raise ValueError('Use a non-empty list of exact chat IDs or CHAT_ aliases.')
    aliases = {c for c in chats or () if re.fullmatch(ALIAS, c)}
    snapshot = _snapshot(accounts, ref, generation, bool(aliases), operations)
    wide, excluded, blocked, saved = snapshot
    known = {alias: jid for alias, jid in saved.items() if isinstance(jid, str)
             and legacy_permissions.CHAT.fullmatch(jid) and chat_alias(generation, jid) == alias}
    # A revoked alias may never have been registered. For an unbounded request
    # restrict to the enumerated identities rather than trust an incomplete denylist.
    unknown_blocks = not chats and bool(blocked - known.keys())
    if wide and (aliases - known.keys() or unknown_blocks):
        if archive is None:
            raise _denied()
        candidates = archive(dict(operation='all_chat_ids', include_orphans=True))
        if not isinstance(candidates, list) or snapshot != _snapshot(accounts, ref, generation, bool(aliases), operations):
            raise _denied()
        for jid in candidates:
            if isinstance(jid, str) and legacy_permissions.CHAT.fullmatch(jid):
                alias = chat_alias(generation, jid)
                if known.setdefault(alias, jid) != jid:
                    raise _denied()
    excluded.update(known[alias] for alias in blocked if alias in known)
    if chats:
        targets = {known.get(c) if c in aliases else c for c in chats}
        if None in targets or targets & excluded or any(chat_alias(generation, jid) in blocked for jid in targets):
            raise _denied()
        if not wide and not targets.issubset(known.values()):
            raise _denied()
    elif wide and not unknown_blocks:
        return dict(allowed=None, excluded=sorted(excluded))
    else:
        targets = set(known.values()) - excluded
        if not targets:
            raise _denied()
    return dict(allowed=sorted(targets), excluded=sorted(excluded))
