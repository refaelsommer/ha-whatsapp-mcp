"""Build the narrow worker policy for a verified, account-local owner approval."""
from contextlib import closing
from copy import deepcopy
import hashlib
import json
import os
import re
import secrets
import stat

from accounts import SLOTS, account_is_current

MAX_ALIAS_REGISTRY_BYTES = 1024 * 1024


def approved_profile(profile, ref, alias, registry, owner_record, generation):
    """owner_record comes from trusted owner storage, never from MCP arguments."""
    if (ref not in SLOTS or not generation or not isinstance(alias, str)
            or not re.fullmatch(r'AUTO_[0-9A-F]{24}', alias)):
        raise ValueError('Invalid invocation reference')
    if not isinstance(registry, dict):
        raise ValueError('Invalid alias registry')
    jid = registry.get(alias)
    if (not isinstance(jid, str)
            or not re.fullmatch(r'(?:[0-9]+(?:-[0-9]+)?@g\.us|[0-9]+@(?:lid|s\.whatsapp\.net))', jid)
            or owner_record != dict(account=ref, generation=generation, alias=alias, jid=jid)):
        raise ValueError('Matching owner approval required')
    updated = deepcopy(profile)
    policy = json.loads(updated['policy'])
    if policy.get('account') != ref:
        raise ValueError('Worker account mismatch')
    fields = {'list_messages': 'chat_jid', 'message_context': 'chat_jid', 'send_message': 'recipient'}
    seen = set()
    for grant in policy['grants']:
        tool = grant['tool']
        if tool not in fields:
            continue
        field = fields[tool]
        values = grant.get('arguments', {}).get(field)
        if tool in seen or not isinstance(values, list) or not values:
            raise ValueError('Expected an existing chat-constrained grant')
        seen.add(tool)
        if jid not in values:
            values.append(jid)
    if seen != fields.keys() or not updated.get('send_recipients'):
        raise ValueError('Existing invocation read and text permissions required')
    if jid not in updated['send_recipients']:
        updated['send_recipients'].append(jid)
    updated['policy'] = json.dumps(policy, separators=(',', ':'))
    return updated


class InvokedApprovals:
    """Consume operator-provisioned receipts and persist exact-chat activations."""
    def __init__(self, accounts, root, profiles, receipts):
        self.accounts, self.root, self.profiles = accounts, root, profiles
        if not isinstance(receipts, dict):
            raise ValueError('Invalid invocation approval records')
        self.receipts = receipts
        self.write_bindings = {}
        with closing(accounts.connect()) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS invoked_approvals '
                       '(receipt TEXT PRIMARY KEY, binding TEXT NOT NULL)')

            db.execute('CREATE TABLE IF NOT EXISTS owner_chat_receipts '
                       '(receipt TEXT PRIMARY KEY, record TEXT UNIQUE NOT NULL)')

    def owner_record(self, receipt):
        if receipt in self.receipts:
            return self.receipts[receipt]
        with closing(self.accounts.connect()) as db:
            row = db.execute('SELECT record FROM owner_chat_receipts WHERE receipt=?', (receipt,)).fetchone()
        return json.loads(row[0]) if row else None

    @staticmethod
    def _begin_current_write(db, ref, generation):
        db.execute('BEGIN IMMEDIATE')
        if not account_is_current(db, ref, generation):
            raise ValueError('Owner approval required')

    def issue(self, ref, generation, alias, jid):
        record = dict(account=ref, generation=generation, alias=alias, jid=jid)
        self._verified(ref, alias, record)
        encoded = json.dumps(record, sort_keys=True)
        with closing(self.accounts.connect()) as db, db:
            self._begin_current_write(db, ref, generation)
            db.execute('INSERT OR IGNORE INTO owner_chat_receipts VALUES (?,?)',
                       (secrets.token_urlsafe(32), encoded))
            return db.execute('SELECT receipt FROM owner_chat_receipts WHERE record=?', (encoded,)).fetchone()[0]

    def _binding(self, ref, alias, receipt):
        if not isinstance(receipt, str) or not re.fullmatch('[A-Za-z0-9_-]{32,96}', receipt):
            raise ValueError('Owner approval required')
        return self._verified(ref, alias, self.owner_record(receipt))

    def _verified(self, ref, alias, record):
        if (not isinstance(record, dict) or record.get('account') != ref
                or record.get('alias') != alias or ref not in self.profiles or ref not in SLOTS):
            raise ValueError('Owner approval required')
        generation = record.get('generation')
        if not isinstance(generation, str):
            raise ValueError('Owner approval required')
        with closing(self.accounts.connect()) as db:
            if not account_is_current(db, ref, generation):
                raise ValueError('Owner approval required')
        path = self.root / 'account-config' / ref / 'slack-watch-chats.json'
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), 'rb') as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise ValueError('Invalid alias registry')
            raw = source.read(MAX_ALIAS_REGISTRY_BYTES + 1)
            if len(raw) > MAX_ALIAS_REGISTRY_BYTES:
                raise ValueError('Oversized alias registry')
            registry = json.loads(raw)
        approved_profile(self.profiles[ref], ref, alias, registry, record, generation)
        binding = hashlib.sha256(json.dumps([record, self.profiles[ref]['policy']],
                                 sort_keys=True).encode()).hexdigest()
        return generation, binding

    def activate(self, ref, args):
        if set(args) != {'alias', 'approval_ref'}:
            raise ValueError('Exact approval reference and alias required')
        receipt, alias = args['approval_ref'], args['alias']
        generation, binding = self._binding(ref, alias, receipt)
        with closing(self.accounts.connect()) as db, db:
            self._begin_current_write(db, ref, generation)
            db.execute('INSERT OR IGNORE INTO invoked_approvals VALUES (?,?)', (receipt, binding))
            if db.execute('SELECT binding FROM invoked_approvals WHERE receipt=?',
                          (receipt,)).fetchone() != (binding,):
                raise ValueError('Approval binding changed')
        return {'content': [{'type': 'text', 'text': 'Approval recorded. Applied at worker startup.'}]}

    def profile(self, ref):
        profile = self.profiles.get(ref)
        if profile is None:
            return None
        with closing(self.accounts.connect()) as db:
            records = db.execute('SELECT receipt,binding FROM invoked_approvals').fetchall()
        for receipt, binding in records:
            record = self.owner_record(receipt)
            if not isinstance(record, dict) or record.get('account') != ref:
                continue
            try:
                _, current = self._binding(ref, record['alias'], receipt)
            except (ValueError, OSError, KeyError):
                continue
            if binding == current:
                profile = approved_profile(profile, ref, record['alias'],
                    {record['alias']: record['jid']}, record, self.accounts.generation(ref))
        targets = self.write_bindings.get(ref,{})
        if targets:
            profile = deepcopy(profile)
            manifest = json.loads(profile['policy'])
            for jid in targets:
                if jid not in profile['send_recipients']:
                    profile['send_recipients'].append(jid)
                for grant in manifest['grants']:
                    field = {'send_message':'recipient','typing':'chat_jid','message_context':'chat_jid'}.get(grant['tool'])
                    if (grant['tool'] == 'group_info' and jid.endswith('@g.us')
                            and grant.get('argument_scope') == 'constrained'
                            and isinstance(grant.get('arguments', {}).get('chat_jid'), list)):
                        field = 'chat_jid'
                    if field and jid not in grant['arguments'][field]:
                        grant['arguments'][field].append(jid)
            profile['policy'] = json.dumps(manifest,separators=(',',':'))
        return profile
