"""Read models for the dashboard's automation action history."""
from contextlib import closing
from dataclasses import dataclass
import sqlite3


@dataclass(frozen=True)
class ActionHistoryEntry:
    stamp: str
    key: str
    state: str
    name: str


class ActionHistoryRepository:
    def __init__(self, accounts):
        self.accounts = accounts

    def latest_first(self):
        with closing(self.accounts.connect()) as db:
            rows = db.execute("""SELECT h.stamp,d.key,h.state,json_extract(d.definition,'$.name')
                FROM dashboard_action_history h LEFT JOIN invocation_lanes l ON l.lane=h.key
                JOIN dot_automations d ON d.key=coalesce(l.responder,h.key) ORDER BY h.id DESC""")
            return tuple(ActionHistoryEntry(*row) for row in rows)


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
            for value in (entry.stamp, entry.key, entry.state, translate(entry.state), entry.name)
        ))
        return cls(visible, 'dashboard.no_matches' if entries else 'dashboard.no_recorded_actions_yet')
