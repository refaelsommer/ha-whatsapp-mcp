"""Resolve history scope from linked accounts, independently of model input."""
from contextlib import closing

from accounts import account_is_current
from member_roster import GROUP, PERSON


class LinkedChats:
    """Keep the original account generation pinned across worker restarts."""
    def __init__(self, accounts):
        self.accounts = accounts
        self.generations = {}
        self.owners = {}
        self.self_only = set()

    def register(self, ref, generation, owner, *, self_only=False):
        if not owner or not PERSON.fullmatch(owner):
            raise ValueError('Missing linked identity')
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if not account_is_current(db,ref,generation):
                raise ValueError('Unverified history account')
            db.execute('''CREATE TABLE IF NOT EXISTS context_account_bindings(
                ref TEXT PRIMARY KEY,generation TEXT NOT NULL,owner TEXT NOT NULL)''')
            db.execute('INSERT OR IGNORE INTO context_account_bindings VALUES(?,?,?)',(ref,generation,owner))
            if db.execute('SELECT generation,owner FROM context_account_bindings WHERE ref=?',
                          (ref,)).fetchone()!=(generation,owner):
                raise ValueError('History account changed; review required')
        if self_only:
            self.self_only.add(ref)
        self.owners[ref] = owner
        self.generations[ref] = generation

    def __contains__(self, key):
        ref, chat = key
        return (ref in self.generations and isinstance(chat,str)
                and (ref not in self.self_only or chat==self.owners[ref])
                and bool(PERSON.fullmatch(chat) or GROUP.fullmatch(chat)))

    def __getitem__(self,key):
        if key not in self:
            raise KeyError('Chat outside linked scope')
        ref, chat = key
        if chat==self.owners[ref]:
            return 'owner-self'
        return 'group' if GROUP.fullmatch(chat) else 'dm'

    def permits(self, account, chat, scope):
        key = account,chat
        # Preserve member-labeled records on transfer without granting recall.
        return key in self and (scope==self[key] or (scope=='member' and self[key]=='dm'))
