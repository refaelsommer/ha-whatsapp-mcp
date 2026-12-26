"""Read models for the dashboard's automation action history."""
from contextlib import closing
from dataclasses import dataclass, replace
import sqlite3
import subprocess

import archive_client
from invocation_identity import invocation_action_key
from invocation_queue import preview_worker


@dataclass(frozen=True)
class ActionHistoryEntry:
    stamp: str
    key: str
    state: str
    name: str
    request: str = ''
    reply: str = ''
    executor: str = ''
    account_name: str = ''


class ActionHistoryRepository:
    """Only identifiers are retained. Fetch visible text once per account per page."""
    def __init__(self, accounts, workers=None):
        self.accounts = accounts
        self.workers = workers

    def _snapshot(self, account):
        entries, targets, access = {}, {}, {}
        with closing(self.accounts.connect()) as db:
            db.execute('BEGIN')
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            rows = db.execute("""SELECT h.id,h.stamp,d.key,h.state,json_extract(d.definition,'$.name'),
                    h.action,s.account,s.generation,s.chat,s.message_id,s.kind,s.source_time,
                    unixepoch(s.source_time),v.receipt,v.final_hash,x.bot,a.name
                FROM dashboard_action_history h LEFT JOIN invocation_lanes l ON l.lane=h.key
                JOIN dot_automations d ON d.key=coalesce(l.responder,h.key)
                LEFT JOIN action_executors x ON x.key=h.key AND x.action=h.action
                LEFT JOIN dashboard_action_sources s ON s.key=h.key AND s.action=h.action
                    AND json_extract(d.bindings,'$."' || s.account || '"')=s.generation
                LEFT JOIN accounts a ON a.ref=s.account AND a.request_key=s.generation
                    AND NOT EXISTS (SELECT 1 FROM deleting WHERE ref=s.account)
                LEFT JOIN invocation_delivery v ON v.action=h.action AND v.automation=h.key
                    AND h.state='complete' AND v.state='confirmed'
                ORDER BY h.id DESC""")
            for row in rows:
                index = row[0]
                action,ref,generation,chat,mid,kind,stamp,seconds,receipt,digest,bot,name = row[5:]
                verified = (name is not None and kind in ('new','edit','reaction') and seconds is not None
                            and invocation_action_key(ref,generation,chat,mid,(kind,stamp)) == action)
                # Filter before any archive reads and again on the post-read snapshot.
                if account and account != (ref if verified else 'unknown'):
                    continue
                entries[index] = ActionHistoryEntry(*row[1:5], executor=bot or '',
                                                    account_name=name if verified else '')
                if not verified:
                    continue
                scope = ref,generation,chat
                if scope not in access:
                    access[scope] = preview_worker(db,tables,self.workers,*scope)
                if access[scope]:
                    targets[index] = (scope,access[scope],action,(index,chat,mid,kind,seconds,receipt,digest))
        return entries, targets

    def latest_first(self, account=''):
        entries, targets = self._snapshot(account)
        if not targets:
            return tuple(entries.values())
        batches = {}
        for (ref,_,_),_,_,target in targets.values():
            batches.setdefault(ref,[]).append(target)
        messages = {}
        for ref, batch in batches.items():
            try:
                values = archive_client.query(self.workers.storage,ref,
                    dict(operation='action_messages',targets=batch))
            except (OSError,ValueError,subprocess.SubprocessError):
                continue
            if isinstance(values,dict):
                for index,*_ in batch:
                    pair = values.get(str(index))
                    if isinstance(pair,list) and len(pair)==2 and all(isinstance(v,str) for v in pair):
                        messages[index] = pair
        # No transaction during worker I/O. Recheck grants, exact rows and worker identity.
        entries, current = self._snapshot(account)
        for index, (request,reply) in messages.items():
            if (current.get(index)==targets[index] and current[index][1] is targets[index][1]):
                entries[index] = replace(entries[index], request=request,reply=reply)
        return tuple(entries.values())


@dataclass(frozen=True)
class ActionHistoryViewModel:
    entries: tuple
    message: str = ''
    show_search: bool = True

    @classmethod
    def load(cls, repository, enabled, query, translate, account=''):
        if not enabled:
            return cls((), 'dashboard.library_disabled', False)
        try:
            entries = repository.latest_first(account)
        except sqlite3.Error:
            return cls((), 'dashboard.history_unavailable', False)
        from assignments import RESPONDER
        entries = tuple(replace(e, name=translate('assignment.direct_title'))
                        if e.key == RESPONDER else e for e in entries)
        term = query.casefold()
        visible = tuple(entry for entry in entries if any(
            term in str(value or '').casefold()
            for value in (entry.stamp, entry.key, entry.state, translate(entry.state), entry.name,
                          entry.request, entry.reply, entry.executor, entry.account_name,
                          translate('dashboard.actions.bot_' + (entry.executor or 'unknown')))
        ))
        return cls(visible, 'dashboard.no_matches' if entries or account else 'dashboard.no_recorded_actions_yet')


def recover_receipted_executors(accounts, service):
    """Recover pre-attribution rows only from a unique managed owner turn pair.

    Run at startup before serving requests. No WhatsApp body, current assignment
    or definition label is used as evidence of who executed the action.
    """
    from assignments import default_responder
    from automation_state import digest
    from context_repository import awaiting_activation, busy
    try:
        with closing(accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if busy(db) or awaiting_activation(db):
                return
            active = default_responder(db)
            rows = db.execute("""SELECT DISTINCT s.key,s.action,s.account,s.generation,
                        s.chat,s.message_id,s.kind,s.source_time,v.receipt
                FROM dashboard_action_history h
                JOIN dashboard_action_sources s ON s.key=h.key AND s.action=h.action
                JOIN accounts a ON a.ref=s.account AND a.request_key=s.generation
                JOIN invocation_delivery v ON v.automation=s.key AND v.action=s.action
                JOIN automation_actions j ON j.key=s.key AND j.action=s.action
                LEFT JOIN action_executors x ON x.key=s.key AND x.action=s.action
                WHERE x.bot IS NULL AND h.state='complete' AND j.state='complete'
                    AND v.state='confirmed' AND v.receipt IS NOT NULL
                    AND NOT EXISTS (SELECT 1 FROM deleting WHERE ref=s.account)""").fetchall()
            if not rows:
                return
            path = service.path(db,active)
            if not path:
                return
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=1)) as reader:
                reader.execute('PRAGMA trusted_schema=OFF')
                reader.execute('BEGIN')
                for key,action,ref,gen,chat,mid,kind,stamp,receipt in rows:
                    if (service.generations.get(ref)!=gen or not receipt
                            or invocation_action_key(ref,gen,chat,mid,(kind,stamp))!=action):
                        continue
                    try:
                        if service.selected(db,active,ref,chat)!=path:
                            continue
                    except ValueError:
                        continue
                    matches = reader.execute("""SELECT a.source_bot,u.event_ref,a.event_ref
                        FROM turns a JOIN turns u ON u.account=a.account AND u.chat_id=a.chat_id
                            AND u.event_ref=a.reply_to_event_ref AND u.source_bot=a.source_bot
                        WHERE a.account=? AND a.chat_id=? AND a.message_id=? AND u.message_id=?
                            AND a.role='assistant' AND u.role='user'
                            AND a.caller_kind='owner' AND u.caller_kind='owner'
                            AND a.status='ok' AND u.status='ok' LIMIT 2""",(ref,chat,receipt,mid)).fetchall()
                    if len(matches)==1:
                        bot,event,reply = matches[0]
                        if bot in ('dot','grok') and reply==digest(f'reply:{bot}:{event}:0')[:32]:
                            db.execute('INSERT INTO action_executors VALUES(?,?,?)',(key,action,bot))
    except (sqlite3.Error, ValueError, OSError):
        # Optional evidence must never block startup or trigger a content fallback.
        print('Historical action attribution unavailable', flush=True)
