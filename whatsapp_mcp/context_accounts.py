"""Resolve history scope from linked accounts, independently of model input."""
from contextlib import closing
from hashlib import sha256
import re

from account_inventory import stamp

from accounts import account_is_current
from member_roster import GROUP, PERSON


class LinkedChats:
    """Keep the original account generation pinned across worker restarts."""
    def __init__(self, accounts):
        self.accounts = accounts
        self.generations = {}
        self.owners = {}
        self.self_only = set()
        self.automatic = False
        self.unavailable = set()

    @classmethod
    def selected(cls, entries, accounts, catalog, resolve_self, *, isolate_missing=False):
        """Accept new chats without enrolling future or replacement phones."""
        if not isinstance(entries, list) or not entries:
            raise ValueError('Missing selected accounts')
        selected = {}
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != {'account', 'generation_stamp', 'self_only'}:
                raise ValueError('Invalid selected account')
            ref = entry['account']
            if not isinstance(ref, str) or ref in selected:
                raise ValueError('Invalid selected account')
            generation = catalog.local_generations.get(ref)
            if not generation or stamp(ref, generation) != entry['generation_stamp']:
                raise ValueError('Unverified account generation')
            if type(entry['self_only']) is not bool or (ref in getattr(catalog, 'paired_phones', {}) and not entry['self_only']):
                raise ValueError('Invalid account scope')
            selected[ref] = generation, entry['self_only']
        policy = cls(accounts)
        for ref, (generation, self_only) in selected.items():
            owner = resolve_self(ref)
            if isolate_missing and owner is None:
                policy.unavailable.add(ref)
                continue
            policy.register(ref, generation, owner, self_only=self_only)
        return policy

    def include_linked(self, catalog, resolve_self):
        """Only configured local routes qualify. Persist the SELF ceiling across rebuilds."""
        self.automatic = True
        for ref, generation in catalog.local_generations.items():
            if not generation or ref in self.generations or ref in self.unavailable:
                continue
            paired = ref in getattr(catalog, 'paired_phones', {})
            if not paired and ref not in catalog.invocation_providers:
                continue
            restricted = paired or ref in getattr(catalog, 'self_only_routes', ())
            owner = resolve_self(ref)
            if owner is None:
                self.unavailable.add(ref)
                continue
            self.register(ref, generation, owner, self_only=restricted)

    def register(self, ref, generation, owner, *, self_only=False):
        if ref in self.unavailable or not owner or not PERSON.fullmatch(owner):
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
            if self.automatic:
                db.execute('CREATE TABLE IF NOT EXISTS context_self_ceiling(ref TEXT PRIMARY KEY)')
                if self_only:
                    db.execute('INSERT OR IGNORE INTO context_self_ceiling VALUES(?)', (ref,))
                self_only = db.execute('SELECT 1 FROM context_self_ceiling WHERE ref=?', (ref,)).fetchone()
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


class BackupScope:
    """Exact standalone snapshot membership. No reader or invocation routes."""
    def __init__(self, entries, accounts, resolve_self, paired):
        if not isinstance(entries,list) or not entries:
            raise ValueError('Missing backup scope')
        self.generations = {}
        self.allowed = {}
        for entry in entries:
            if not isinstance(entry,dict) or set(entry)!={'account','generation_stamp','scope','chat_sha256'}:
                raise ValueError('Invalid backup binding')
            ref, scope, key = entry['account'],entry['scope'],entry['chat_sha256']
            gen = accounts.generation(ref)
            if not gen or stamp(ref,gen)!=entry['generation_stamp']:
                raise ValueError('Unverified backup generation')
            if (scope not in ('owner-self','group','dm') or (ref in paired and scope!='owner-self')
                    or not isinstance(key,str) or not re.fullmatch('[0-9a-f]{64}',key)
                    or (ref,key) in self.allowed):
                raise ValueError('Invalid backup scope')
            owner = resolve_self(ref)
            if (not owner or not PERSON.fullmatch(owner)
                    or (self.fingerprint(owner)==key)!=(scope=='owner-self')):
                raise ValueError('Unverified linked identity')
            self.generations[ref] = gen
            self.allowed[ref,key] = scope

    @staticmethod
    def fingerprint(chat):
        return sha256(chat.encode('utf-8')).hexdigest()

    def permits(self,ref,chat,scope):
        return (isinstance(chat,str) and bool((GROUP if scope=='group' else PERSON).fullmatch(chat))
                and self.allowed.get((ref,self.fingerprint(chat)))==scope)
