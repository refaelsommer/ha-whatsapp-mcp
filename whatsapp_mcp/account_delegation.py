"""Directional grants between linked accounts in the registry transaction."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Delegation:
    account: str
    name: str
    source_generation: str
    target_generation: str
    role: str
    chat_scope: str

    @property
    def selection(self):
        return self.role + '_all' if self.chat_scope == 'all' else self.role


def delegations(db, source, generation=None, *, target=None):
    rows = db.execute("""SELECT t.ref,t.name,s.request_key,t.request_key,
            coalesce(p.role,'none'),coalesce(p.chat_scope,'approved')
        FROM accounts s JOIN accounts t ON t.ref<>s.ref
        LEFT JOIN account_permissions p ON p.source=s.request_key AND p.target=t.request_key
        WHERE s.ref=? AND (? IS NULL OR s.request_key=?) AND s.ref NOT IN (SELECT ref FROM deleting)
          AND t.ref NOT IN (SELECT ref FROM deleting) AND (? IS NULL OR t.ref=?)
        ORDER BY t.ref""", (source, generation, generation, target, target))
    return [Delegation(*row) for row in rows]


def permission_targets(db, source, generation=None, *, target=None):
    return [(row.account, row.name, row.source_generation, row.target_generation, row.selection)
            for row in delegations(db, source, generation, target=target)]


def set_delegation(db, source, target, generation, target_generation, role, *, expected_role):
    if not target or source == target or role not in ('none','read','write','read_all','write_all'):
        raise ValueError('Invalid permission')
    rows = delegations(db, source, generation, target=target)
    if not rows or rows[0].source_generation != generation or rows[0].target_generation != target_generation:
        raise ValueError('Account changed')
    if expected_role is not None and rows[0].selection != expected_role:
        raise ValueError('Delegated role changed')
    if role == 'none':
        db.execute('DELETE FROM account_permissions WHERE source=? AND target=?', (generation, target_generation))
        return
    db.execute("""INSERT INTO account_permissions(source,target,role,chat_scope) VALUES (?,?,?,?)
        ON CONFLICT(source,target) DO UPDATE SET role=excluded.role,chat_scope=excluded.chat_scope""",
        (generation, target_generation, role.removesuffix('_all'), 'all' if role.endswith('_all') else 'approved'))
