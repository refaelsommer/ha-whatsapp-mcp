"""Read current dashboard member approvals and policies from one database snapshot."""
from contextlib import closing
from dataclasses import dataclass
import json

from accounts import MEMBER_REQUEST_TTL
from member_policy import DEFAULTS, SCOPE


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
