"""Read current dashboard member approvals and policies from one database snapshot."""
from contextlib import closing
from dataclasses import dataclass
import json

from accounts import MEMBER_REQUEST_TTL
from member_policy import DEFAULTS, SCOPE, defaults


@dataclass(frozen=True)
class MemberRow:
    key: str
    account: str
    account_label: str
    chat: str
    person: str
    jid: str
    topics: str
    topic_revision: int
    operation: str
    created: int = 0
    rule_revision: int = 0
    allowed: tuple = ()
    defaults: tuple = ()


class MemberDirectory:
    def __init__(self, accounts):
        self.accounts = accounts

    def default_rules(self, generation):
        with closing(self.accounts.connect()) as db:
            return defaults(db, generation)

    def chat_topics(self, generation, chat):
        with closing(self.accounts.connect()) as db:
            row = db.execute('SELECT topics,revision FROM invocation_topics WHERE generation=? AND chat=?',
                             (generation, chat)).fetchone()
        return row if row is not None else ('', 0)

    def pending_target(self, request):
        with closing(self.accounts.connect()) as db:
            return db.execute("""SELECT a.ref,r.chat,r.participant,r.action
                FROM invocation_permission_requests r JOIN accounts a ON a.request_key=r.generation
                WHERE r.id=? AND r.expires>unixepoch() AND a.ref NOT IN (SELECT ref FROM deleting)""",
                              (request,)).fetchone()

    def invocation_status(self, account, grant, message=None):
        with closing(self.accounts.connect()) as db:
            row = db.execute("""SELECT i.kind,i.source_time,i.state,i.expires<=unixepoch(),
                    i.next_wake>0,i.receipt IS NOT NULL,i.ref
                FROM invocation_participants p JOIN accounts a ON a.request_key=p.generation
                LEFT JOIN member_invocations i ON i.grant_id=p.id AND i.generation=p.generation
                    AND i.chat=p.chat AND i.participant=p.participant AND (? IS NULL OR i.message=?)
                WHERE a.ref=? AND p.id=? AND a.ref NOT IN (SELECT ref FROM deleting)
                ORDER BY julianday(i.source_time) DESC,i.rowid DESC LIMIT 1""",
                (message, message, account, grant)).fetchone()
        if row is None:
            return None
        if row[0] is None:
            return {'latest': None}
        trigger, source_time, state, expired, selected, has_receipt, event_ref = row
        latest = dict(trigger=trigger, source_time=source_time, state=state, expired=bool(expired),
                      wake_selected=bool(selected), has_receipt=bool(has_receipt))
        if message is not None:
            latest['event_ref'] = event_ref
        return {'latest': latest}

    def list(self, ref, pending):
        # One SELECT includes the same grant, defaults and revisions. Revocation
        # during rendering cannot remove a row between two reads of its policy.
        if pending:
            source = 'invocation_permission_requests'
            extra = 'r.action, r.expires - ?'
            joins = ''
            condition = 'AND r.expires > unixepoch()'
            params = (MEMBER_REQUEST_TTL, ref, ref)
        else:
            source = 'invocation_participants'
            extra = """coalesce(m.revision,0), m.rules, d.rules, f.grant_id"""
            joins = """LEFT JOIN invocation_member_rules m ON m.grant_id=r.id
                       LEFT JOIN member_defaults d ON d.generation=r.generation
                       LEFT JOIN flat_member_grants f ON f.grant_id=r.id"""
            condition = ''
            params = (ref, ref)
        with closing(self.accounts.connect()) as db:
            rows = db.execute(f"""SELECT r.id,a.ref,a.name,r.group_name,r.participant_name,r.chat,
                    coalesce(t.topics,''),coalesce(t.revision,0),{extra}
                FROM {source} r JOIN accounts a ON a.request_key=r.generation
                LEFT JOIN invocation_topics t ON t.generation=r.generation AND t.chat=r.chat
                {joins}
                WHERE a.ref NOT IN (SELECT ref FROM deleting) AND (? IS NULL OR a.ref=?) {condition}
                ORDER BY a.name,r.group_name,r.participant_name""", params)
            if pending:
                return [MemberRow(*row) for row in rows]
            return [self._approved(row) for row in rows]

    @staticmethod
    def _approved(row):
        *identity, topics, topic_revision, rule_revision, rules, defaults, flat_grant = row
        allowed = tuple(json.loads(rules)) if rules else ()
        if topics and topics != SCOPE and flat_grant is None:
            allowed = (topics, *allowed)
        return MemberRow(*identity, topics, topic_revision, 'grant', rule_revision=rule_revision,
                         allowed=allowed, defaults=tuple(json.loads(defaults)) if defaults else DEFAULTS)
