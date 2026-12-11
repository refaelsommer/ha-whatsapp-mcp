"""Ingress review of stale invocation child reservations, including orphaned media sends."""
from contextlib import closing
from hashlib import sha256
from html import escape
from dashboard_controls import hidden_inputs, submit_button
from dashboard_views import event_time
from invocation_timing import STALE_QUEUE_DISPLAY_SECONDS
import json


def _rows(db, lane=None, action=None):
    required = {'invocation_lanes', 'automation_actions', 'automation_runtime'}
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not required <= tables:
        return []
    created = 'NULL'
    times_join = ''
    if 'invocation_booking_times' in tables:
        created = 't.created'
        times_join = 'LEFT JOIN invocation_booking_times t ON t.key=a.key AND t.action=a.action'
    return db.execute(f"""SELECT l.lane,a.action,a.state,a.evidence,r.epoch,s.name,l.chat,l.responder,{created}
        FROM automation_actions a JOIN invocation_lanes l ON l.lane=a.key
        JOIN accounts s ON s.ref=l.account AND s.request_key=l.generation
        JOIN automation_runtime r ON r.key=l.lane {times_join}
        WHERE a.state IN ('uncertain','reserved') AND length(a.action)=68
          AND substr(a.action,1,4)='sub.' AND substr(a.action,5) NOT GLOB '*[^0-9a-f]*'
          AND r.expires<=unixepoch() AND l.account NOT IN (SELECT ref FROM deleting)
          AND (? IS NULL OR l.lane=?) AND (? IS NULL OR a.action=?)
        ORDER BY s.name,l.chat,a.action""", (lane,lane,action,action)).fetchall()


def _stamp(row):
    return sha256(json.dumps(row[:5]).encode()).hexdigest()


def close_booking(accounts, lane, action, stamp):
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        rows = _rows(db, lane, action)
        if len(rows)!=1 or _stamp(rows[0])!=stamp:
            raise ValueError('Booking changed. Refresh before continuing.')
        evidence = json.loads(rows[0][3] or '{}')
        evidence['admin_closure'] = {'previous_state': rows[0][2],
                                     'closed_at': db.execute('SELECT unixepoch()').fetchone()[0]}
        db.execute("UPDATE automation_actions SET state='complete',evidence=? WHERE key=? AND action=?",
                   (json.dumps(evidence),lane,action))


def panel(server,tr, *, queue_only=False):
    with closing(server.accounts.connect()) as db:
        db.execute('BEGIN')
        rows = _rows(db)
        # Unknown legacy ages stay visible. The journal and its replay fence are untouched.
        cutoff = db.execute("SELECT unixepoch()-?", (STALE_QUEUE_DISPLAY_SECONDS,)).fetchone()[0]
        recent = [row for row in rows if row[8] is None or row[8] > cutoff]
        active_lanes = {row[0] for row in recent}
        if queue_only:
            rows = recent
        labels = {}
        if rows and db.execute("SELECT count(*) FROM sqlite_master WHERE name IN ('named_aliases','named_read_labels')").fetchone()[0]==2:
            labels = dict(db.execute("""SELECT l.lane,min(n.label) FROM invocation_lanes l
                JOIN named_aliases a ON a.account=l.account AND a.generation=l.generation AND a.jid=l.chat
                JOIN named_read_labels n USING (account,generation,alias) WHERE n.label<>a.alias GROUP BY l.lane"""))
    cards = []
    for row in rows:
        lane,action,state,evidence,_,account,chat,responder,created = row
        stamp = event_time(created or json.loads(evidence or "{}").get("call_utc"),tr)
        fields = hidden_inputs({'lane': lane, 'action': action, 'stamp': _stamp(row), 'token': server.form_token})
        cards.append(f'<li><div><strong><bdi>{escape(labels.get(lane,chat))}</bdi></strong>{stamp}'
                     f'<p><bdi>{escape(account)}</bdi> · <bdi>{escape(responder)}</bdi></p>'
                     f'<p>{tr("Uncertain" if state=="uncertain" else "Reserved")} · <bdi>{action[:16]}…</bdi></p>'
                     f'<details class="booking-confirm"><summary>{tr("Clear booking")}</summary>'
                     f'<p>{tr("Close this booking permanently? Any delivery evidence is kept. The action cannot be retried.")}</p>'
                     f'<form method="post" action="close-booking">{fields}'
                     f'{submit_button(tr("Confirm closure"), "danger")}</form></details></div></li>')
    return (len(rows), '<h2>'+tr('Stale bookings')+'</h2><ul class="settings-list">'+''.join(cards)+'</ul>' if rows else '', active_lanes)
