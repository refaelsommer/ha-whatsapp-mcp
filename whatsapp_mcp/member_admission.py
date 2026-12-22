"""Persist authorized member events before requesting optional WhatsApp feedback."""
from contextlib import closing
import secrets

from member_contract import EVENT_REF_BYTES
from invocation_timing import INVOCATION_WINDOW_SECONDS, MEMBER_FEEDBACK_WAIT_SECONDS


def current_grant(db, account, generation, chat, actor, source_seconds):
    if not chat.endswith('@g.us') and actor != chat:
        return None
    return db.execute("""SELECT p.id,t.revision,coalesce(r.revision,0)
        FROM invocation_participants p JOIN accounts a ON a.request_key=p.generation
        JOIN invocation_topics t ON t.generation=p.generation AND t.chat=p.chat
        LEFT JOIN invocation_member_rules r ON r.grant_id=p.id
        WHERE p.generation=? AND a.ref=? AND p.chat=? AND p.participant=? AND p.created_at<=?
        AND a.ref NOT IN (SELECT ref FROM deleting)""",
        (generation, account, chat, actor, source_seconds)).fetchone()


def admit(db, account, generation, chat, actor, message, kind, stamp, source_seconds, *, feedback):
    grant = current_grant(db, account, generation, chat, actor, source_seconds)
    if not grant:
        return None
    db.execute("DELETE FROM member_invocations WHERE expires<=unixepoch() AND state='pending'")
    if kind == 'new' and db.execute("""SELECT 1 FROM member_invocations
            WHERE generation=? AND chat=? AND participant=? AND message=? AND kind='new'
            AND expires>unixepoch() LIMIT 1""", (generation, chat, actor, message)).fetchone():
        return None
    event = secrets.token_hex(EVENT_REF_BYTES)
    wait = MEMBER_FEEDBACK_WAIT_SECONDS if feedback else 0
    inserted = db.execute("""INSERT OR IGNORE INTO member_invocations
        (ref,generation,chat,participant,grant_id,topic_revision,rule_revision,message,kind,
         source_time,expires,feedback_until)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,unixepoch()+?)""",
        (event, generation, chat, actor, *grant, message, kind, stamp,
         source_seconds + INVOCATION_WINDOW_SECONDS, wait)).rowcount
    return event if inserted else None


def mark_received(accounts, provider, event, chat, message):
    # The admission transaction has committed. A worker timeout must never
    # roll back the source or request a second copy of an unconfirmed reaction.
    try:
        provider.reaction(chat, message, '👀')
    except Exception:
        print('Member invocation reaction unconfirmed', flush=True)
    with closing(accounts.connect()) as db, db:
        db.execute('UPDATE member_invocations SET feedback_until=0 WHERE ref=?', (event,))
