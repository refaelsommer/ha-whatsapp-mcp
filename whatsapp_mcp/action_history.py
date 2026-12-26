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


class ActionHistoryRepository:
    """Only identifiers are retained. Fetch visible text once per account per page."""
    def __init__(self, accounts, workers=None):
        self.accounts = accounts
        self.workers = workers

    def _snapshot(self):
        entries, targets, access = {}, {}, {}
        with closing(self.accounts.connect()) as db:
            db.execute('BEGIN')
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            rows = db.execute("""SELECT h.id,h.stamp,d.key,h.state,json_extract(d.definition,'$.name'),
                    h.action,s.account,s.generation,s.chat,s.message_id,s.kind,s.source_time,
                    unixepoch(s.source_time),v.receipt,v.final_hash
                FROM dashboard_action_history h LEFT JOIN invocation_lanes l ON l.lane=h.key
                JOIN dot_automations d ON d.key=coalesce(l.responder,h.key)
                LEFT JOIN dashboard_action_sources s ON s.key=h.key AND s.action=h.action
                    AND json_extract(d.bindings,'$."' || s.account || '"')=s.generation
                LEFT JOIN invocation_delivery v ON v.action=h.action AND v.automation=h.key
                    AND h.state='complete' AND v.state='confirmed'
                ORDER BY h.id DESC""")
            for row in rows:
                index = row[0]
                entries[index] = ActionHistoryEntry(*row[1:5])
                action,ref,generation,chat,mid,kind,stamp,seconds,receipt,digest = row[5:]
                if (not ref or kind not in ('new','edit','reaction') or seconds is None
                        or invocation_action_key(ref,generation,chat,mid,(kind,stamp)) != action):
                    continue
                scope = ref,generation,chat
                if scope not in access:
                    access[scope] = preview_worker(db,tables,self.workers,*scope)
                if access[scope]:
                    targets[index] = (scope,access[scope],action,(index,chat,mid,kind,seconds,receipt,digest))
        return entries, targets

    def latest_first(self):
        entries, targets = self._snapshot()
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
        entries, current = self._snapshot()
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
    def load(cls, repository, enabled, query, translate):
        if not enabled:
            return cls((), 'dashboard.library_disabled', False)
        try:
            entries = repository.latest_first()
        except sqlite3.Error:
            return cls((), 'dashboard.history_unavailable', False)
        term = query.casefold()
        visible = tuple(entry for entry in entries if any(
            term in str(value or '').casefold()
            for value in (entry.stamp, entry.key, entry.state, translate(entry.state), entry.name, entry.request, entry.reply)
        ))
        return cls(visible, 'dashboard.no_matches' if entries else 'dashboard.no_recorded_actions_yet')
