"""Read-only public project facts on the isolated member route, one claim per event."""
from contextlib import closing
from dataclasses import asdict, dataclass
import hmac
import json
import re
import secrets

from context_repository import awaiting_activation, busy
from member_contract import (MAX_ANSWER_CHARS, PROJECT_FACTS, PROJECT_KINDS,
                             TOKEN_PATTERN, valid_event_ref)
from member_policy import defaults
from member_roster import GROUP


# Reviewer input only. The broker accepts enumerated selectors, never these strings.
SCOPES = {
    'status': 'Share the public development status and tests with this group.',
    'fields': 'Share public schema field names, types and meanings with this group, without values.',
    'link': 'Share the public project link with this group.',
}


def _require(condition):
    if not condition:
        raise ValueError('Member project unavailable')


@dataclass(frozen=True)
class Binding:
    account: str
    generation: str
    chat: str
    grant_id: str
    topic_revision: int
    rule_revision: int
    default_revision: int
    project: str
    kinds: tuple[str, ...]
    valid_from: int

    def __post_init__(self):
        _require(all(type(x) is str and x and x.strip() == x
                     for x in (self.account, self.generation, self.chat, self.grant_id, self.project)))
        _require(GROUP.fullmatch(self.chat) and re.fullmatch('[a-z][a-z0-9_-]{0,63}', self.project))
        _require(all(type(n) is int and n >= 0 for n in
                     (self.topic_revision, self.rule_revision, self.default_revision, self.valid_from)))
        _require(type(self.kinds) is tuple and self.kinds
                 and all(type(k) is str and k in PROJECT_FACTS for k in self.kinds)
                 and len(set(self.kinds)) == len(self.kinds))


def _hash(token, *values):
    packed = json.dumps(values, sort_keys=True, separators=(',', ':')).encode()
    return hmac.digest(token.encode(), packed, 'sha256').hex()


def guard_disabled(db, event, decision):
    """Protect an earlier claim even after a responder change or configuration removal."""
    if decision in ('clarify', 'decline'):
        return
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='member_project_requests'").fetchone():
        _require(not db.execute('SELECT 1 FROM member_project_requests WHERE event_ref=?', (event,)).fetchone())


class MemberProjects:
    """The injected authenticated broker owns peer verification, scope and correlation."""

    def __init__(self, bindings, broker):
        _require(type(bindings) is tuple and all(type(b) is Binding for b in bindings))
        self._by_grant = {b.grant_id: b for b in bindings}
        _require(len(self._by_grant) == len(bindings) and callable(broker))
        self._broker = broker
        self._endpoint = getattr(broker, 'endpoint_digest', None)
        _require(type(self._endpoint) is str and re.fullmatch('[a-f0-9]{64}', self._endpoint))

    def _claim(self, responder, db, event, token, kind, language):
        """Recheck SQLite state under the caller's transaction without external I/O."""
        _require(responder.bot == 'dot' and not awaiting_activation(db) and not busy(db)
                 and callable(responder.review_answer)
                 and self._broker.endpoint_digest == self._endpoint)
        policy, proof = responder._policy_proof(db, event, token)
        row = db.execute("""SELECT i.grant_id,i.generation,unixepoch(i.source_time),w.revision
            FROM member_invocations i JOIN assignment_wakes w ON w.bot=?
            WHERE i.ref=? AND i.state='preparing' AND i.kind IN ('new','edit')
              AND unixepoch(i.source_time)<=unixepoch()""", (responder.bot, event)).fetchone()
        _require(row)
        grant, generation, stamp, revision = row
        bound = self._by_grant.get(grant)
        required = PROJECT_FACTS if kind == 'overview' else (kind,)
        _require(bound and all(k in bound.kinds for k in required) and bound.valid_from <= stamp
                 and (policy['account_ref'], generation, policy['chat_id'], policy['topic_revision'],
                      policy['rule_revision'], defaults(db, generation)[0]) ==
                     (bound.account, bound.generation, bound.chat, bound.topic_revision,
                      bound.rule_revision, bound.default_revision))
        claim = _hash(token, 'claim', event, proof, responder.bot, revision, policy, asdict(bound),
                      self._endpoint, kind, language)
        return bound, claim

    def lookup(self, responder, args):
        """Reserve before review. Exceptions and uncertain outcomes never permit a new claim."""
        _require(type(args) is dict and set(args) == {'event_ref', 'policy_token', 'kind', 'language'})
        event, token = args['event_ref'], args['policy_token']
        kind, language = args['kind'], args['language']
        _require(valid_event_ref(event) and type(token) is str and re.fullmatch(TOKEN_PATTERN, token)
                 and type(kind) is str and kind in PROJECT_KINDS and type(language) is str and language in ('en', 'he'))
        correlation = secrets.token_hex(16)
        with closing(responder.accounts.connect()) as db, db:
            source = responder._read_authorized_source(db, event, token)
            db.execute('BEGIN IMMEDIATE')
            responder._verify_source_proof(db, event, token, source)
            bound, claim = self._claim(responder, db, event, token, kind, language)
            _require(db.execute("""INSERT OR IGNORE INTO member_project_requests
                (event_ref,correlation,kind,language,claim_hash,state) VALUES(?,?,?,?,?,'reserved')""",
                (event, correlation, kind, language, claim)).rowcount == 1)

        def check(db):
            _, fresh = self._claim(responder, db, event, token, kind, language)
            _require(hmac.compare_digest(fresh, claim))
            _require(db.execute("""SELECT 1 FROM member_project_requests WHERE event_ref=?
                AND correlation=? AND claim_hash=? AND state='reserved'""",
                (event, correlation, claim)).fetchone())

        def current():
            # Read the roster and exact current source outside the writer transaction.
            with closing(responder.accounts.connect()) as db:
                check(db)
                responder.verify_chat_read(db, event)
                policy, source = responder.require_current_read(db, event, token)
                check(db)
                return policy, source

        failure = 'rejected'
        try:
            policy, source = current()
            scope = ' '.join(SCOPES[k] for k in PROJECT_FACTS) if kind == 'overview' else SCOPES[kind]
            _require(responder.review_answer(policy, source, scope) is True)
            current()
            failure = 'uncertain'
            answer = self._broker(bound.project, correlation, kind, language)
            failure = 'rejected'
            _require(type(answer) is str and 0 < len(answer) <= MAX_ANSWER_CHARS
                     and answer.strip() == answer)
            policy, source = current()
            _require(responder.review_answer(policy, source, answer) is True)
            current()
            with closing(responder.accounts.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                check(db)
                _require(db.execute("""UPDATE member_project_requests SET state='ready', answer_hash=?
                    WHERE event_ref=? AND correlation=? AND state='reserved'""",
                    (_hash(token, 'answer', claim, answer), event, correlation)).rowcount == 1)
            return dict(state='ready', text=answer)
        except Exception:
            # No source, broker details or response text in diagnostics or the journal.
            with closing(responder.accounts.connect()) as db, db:
                db.execute("""UPDATE member_project_requests SET state=?
                    WHERE event_ref=? AND correlation=? AND state='reserved'""",
                    (failure, event, correlation))
            raise ValueError('Member project unavailable') from None

    def guard(self, responder, db, event, token, decision, text):
        """Called after current source proof in the same transaction as dispatch reservation."""
        if decision in ('clarify', 'decline'):
            return  # MemberResponder builds these fixed replies itself.
        row = db.execute("""SELECT kind,language,claim_hash,answer_hash,state
            FROM member_project_requests WHERE event_ref=?""", (event,)).fetchone()
        if not row:
            return
        kind, language, claim, answer, state = row
        _require(decision == 'answer' and state == 'ready' and db.in_transaction)
        _, fresh = self._claim(responder, db, event, token, kind, language)
        _require(hmac.compare_digest(fresh, claim)
                 and hmac.compare_digest(_hash(token, 'answer', claim, text), answer))
        _require(db.execute("""UPDATE member_project_requests SET state='consumed'
            WHERE event_ref=? AND state='ready'""", (event,)).rowcount == 1)
