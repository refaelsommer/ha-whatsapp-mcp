"""Inspect existing account policies and persist operator revocations without issuing new grants."""
from contextlib import closing
from datetime import datetime
import hashlib
import json
import re
import time

from accounts import account_is_current
from worker_policy import native_policy

CHAT = re.compile(r'(?:[0-9]+(?:-[0-9]+)?@g\.us|[0-9]+@(?:lid|s\.whatsapp\.net))')
FIELDS = ('chat_jid', 'recipient', 'jid', 'chat_ref', 'canonical_jid', 'from_chat_jid', 'group_jid')


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS revoked_legacy_scopes (
        account TEXT, generation TEXT REFERENCES accounts(request_key) ON DELETE CASCADE,
        operation TEXT, field TEXT, target TEXT, PRIMARY KEY(account,generation,operation,field,target))""")


def blocked(db, ref, generation, operation, field, target):
    return bool(db.execute('SELECT 1 FROM revoked_legacy_scopes WHERE account=? AND generation=? '
                           'AND operation=? AND field=? AND target=?',
                           (ref,generation,operation,field,target)).fetchone())


def revoked_targets(db, ref, generation, operation, field):
    rows = db.execute('SELECT target FROM revoked_legacy_scopes WHERE account=? AND generation=? '
                      'AND operation=? AND field=?', (ref, generation, operation, field))
    return {target for target, in rows}


def guard(accounts, ref, operation, args):
    with closing(accounts.connect()) as db:
        generation = accounts.generation(ref)
        for field in FIELDS:
            target = args.get(field)
            if isinstance(target,str) and blocked(db,ref,generation,operation,field,target):
                raise ValueError('This account operation was revoked for this chat')


def inventory(server, account_ref=None):
    entries = {}
    workers = server.workers
    approvals = getattr(workers,'approvals',None)
    if not approvals or not server.catalog:
        return entries
    now = time.time()
    with closing(server.accounts.connect()) as db:
        rows = db.execute('SELECT ref,name,request_key FROM accounts WHERE ref NOT IN (SELECT ref FROM deleting) '
                          'AND (? IS NULL OR ref=?) ORDER BY ref', (account_ref, account_ref)).fetchall()
        for ref, account, generation in rows:
            endpoint = server.catalog.endpoints.get(ref)
            if not endpoint:
                continue
            profile = approvals.profile(ref)
            if profile is None or not account_is_current(db, ref, generation):
                continue
            labels = {jid:alias for alias,jid in profile.get("signal",{}).get("watches",{}).items()}
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='named_aliases'").fetchone():
                for alias,jid,label in db.execute('SELECT n.alias,n.jid,l.label FROM named_aliases n '
                    'JOIN named_read_labels l USING(account,generation,alias) WHERE n.account=? AND n.generation=?',
                    (ref,generation)):
                    labels[alias] = labels[jid] = label
            def add(operation,field,target):
                scope = (ref,generation,operation,field,target)
                if not blocked(db,*scope):
                    key = hashlib.sha256(json.dumps(scope).encode()).hexdigest()
                    entries[key] = (scope,account,labels.get(target,target))
            for grant in json.loads(native_policy(profile)).get('grants',[]):
                operation = grant['tool']
                if operation not in endpoint.allowed_tools or grant.get('argument_scope') != 'constrained':
                    continue
                start,end = (datetime.fromisoformat(grant[k].replace('Z','+00:00')).timestamp()
                             for k in ('starts_at','expires_at'))
                if start <= now < end:
                    for field in FIELDS:
                        for target in grant.get('arguments',{}).get(field,[]):
                            if isinstance(target,str) and CHAT.fullmatch(target):
                                add(operation,field,target)
            for alias,grant in profile.get('named_read_grants',{}).items():
                if grant['expires_at'] > now and 'list_messages' in endpoint.allowed_tools:
                    add('named archive read','alias',alias)
    return entries


def revoke(server,key):
    entry = inventory(server).get(key)
    if not entry:
        raise ValueError('Permission unavailable')
    scope = entry[0]
    with closing(server.accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not account_is_current(db, *scope[:2]):
            raise ValueError('Permission unavailable')
        changed = db.execute('INSERT INTO revoked_legacy_scopes VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING', scope)
        if changed.rowcount != 1:
            raise ValueError('Permission unavailable')
