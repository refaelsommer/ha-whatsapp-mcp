"""Read-only project questions on the isolated member route, one claim per event."""
from contextlib import closing
from dataclasses import asdict, dataclass
import hmac
import json
import re
import secrets

from context_repository import awaiting_activation, busy
from member_contract import MAX_ANSWER_CHARS, TOKEN_PATTERN, valid_event_ref
from member_policy import defaults
from member_roster import GROUP
from project_broker import MAX_QUESTION_CHARS


def _require(condition):
    if not condition:
        raise ValueError('Member project unavailable')


@dataclass(frozen=True)
class Binding:
    account: str
    generation: str
    chat: str
    project: str
    valid_from: int

    def __post_init__(self):
        _require(all(type(x) is str and x and x.strip() == x
                     for x in (self.account, self.generation, self.chat, self.project)))
        _require(GROUP.fullmatch(self.chat) and re.fullmatch('[a-z][a-z0-9_-]{0,63}', self.project))
        _require(type(self.valid_from) is int and self.valid_from >= 0)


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
        self._by_group = {(b.account, b.generation, b.chat): b for b in bindings}
        _require(len(self._by_group) == len(bindings) and callable(broker))
        # Each project resumes a persistent thread containing prior questions.
        # A second source cannot share it, even under a different generation.
        _require(len({b.project for b in bindings}) == len(bindings))
        self._broker = broker
        self._endpoint = getattr(broker, 'endpoint_digest', None)
        _require(type(self._endpoint) is str and re.fullmatch('[a-f0-9]{64}', self._endpoint))

    def offers_lookup(self, db, event, policy):
        """Guidance only. Dispatch still requires the current claim and review."""
        row = db.execute("""SELECT generation,unixepoch(source_time) FROM member_invocations
            WHERE ref=? AND kind IN ('new','edit') AND state IN ('pending','preparing')
              AND unixepoch(source_time)<=unixepoch() AND NOT EXISTS
                (SELECT 1 FROM member_project_requests WHERE event_ref=?)""", (event, event)).fetchone()
        if not row or awaiting_activation(db) or busy(db):
            return False
        generation, stamp = row
        bound = self._by_group.get((policy['account_ref'], generation, policy['chat_id']))
        return bound is not None and bound.valid_from <= stamp and self._broker.endpoint_digest == self._endpoint

    def _claim(self, responder, db, event, token, language):
        """Recheck SQLite state under the caller's transaction without external I/O."""
        _require(responder.bot == 'dot' and not awaiting_activation(db) and not busy(db)
                 and callable(responder.review_answer)
                 and callable(getattr(responder.review_answer, 'approve_question', None))
                 and self._broker.endpoint_digest == self._endpoint)
        policy, proof = responder._policy_proof(db, event, token)
        row = db.execute("""SELECT i.grant_id,i.generation,unixepoch(i.source_time),w.revision,d.revision
            FROM member_invocations i JOIN assignment_wakes w ON w.bot=?
            JOIN member_policy_default_reads d ON d.event_ref=i.ref
            WHERE i.ref=? AND i.state='preparing' AND i.kind IN ('new','edit')
              AND unixepoch(i.source_time)<=unixepoch()""", (responder.bot, event)).fetchone()
        _require(row)
        grant, generation, stamp, revision, default_revision = row
        bound = self._by_group.get((policy['account_ref'], generation, policy['chat_id']))
        _require(bound and bound.valid_from <= stamp and defaults(db, generation)[0] == default_revision)
        # _policy_proof joins the exact current grant, topic and member revisions.
        # Include them and the reviewed rules in the claim even across restarts.
        claim = _hash(token, 'question-v1', event, proof, responder.bot, revision, grant,
                      default_revision, policy, asdict(bound), self._endpoint, language)
        return bound, claim

    def lookup(self, responder, args):
        """Reserve before review. Exceptions and uncertain outcomes never permit a new claim."""
        _require(type(args) is dict and set(args) == {'event_ref', 'policy_token', 'language'})
        event, token = args['event_ref'], args['policy_token']
        language = args['language']
        _require(valid_event_ref(event) and type(token) is str and re.fullmatch(TOKEN_PATTERN, token)
                 and type(language) is str and language in ('en', 'he'))
        correlation = secrets.token_hex(16)
        with closing(responder.accounts.connect()) as db, db:
            source = responder._read_authorized_source(db, event, token)
            db.execute('BEGIN IMMEDIATE')
            responder._verify_source_proof(db, event, token, source)
            bound, claim = self._claim(responder, db, event, token, language)
            _require(db.execute("""INSERT OR IGNORE INTO member_project_requests
                (event_ref,correlation,language,claim_hash,state) VALUES(?,?,?,?,'reserved')""",
                (event, correlation, language, claim)).rowcount == 1)

        def check(db):
            _, fresh = self._claim(responder, db, event, token, language)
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
            _require(len(source) <= MAX_QUESTION_CHARS)
            _require(responder.review_answer.approve_question(policy, source) is True)
            # Re-read the source after the external review. Neither member-supplied
            # arguments nor prior chat messages may supply the project question.
            _require(current() == (policy, source))
            failure = 'uncertain'
            answer = self._broker(bound.project, correlation, source, language)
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
        row = db.execute("""SELECT language,claim_hash,answer_hash,state
            FROM member_project_requests WHERE event_ref=?""", (event,)).fetchone()
        if not row:
            return
        language, claim, answer, state = row
        _require(decision == 'answer' and state == 'ready' and db.in_transaction)
        _, fresh = self._claim(responder, db, event, token, language)
        _require(hmac.compare_digest(fresh, claim)
                 and hmac.compare_digest(_hash(token, 'answer', claim, text), answer))
        _require(db.execute("""UPDATE member_project_requests SET state='consumed'
            WHERE event_ref=? AND state='ready'""", (event,)).rowcount == 1)
