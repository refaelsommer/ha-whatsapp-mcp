"""Optional observations for a bounded, already authorized page in the archive reader."""
from hashlib import sha256
import json
import re
import sqlite3

MAX_MESSAGES = 101
MAX_INSIGHT_BYTES = 128 * 1024
MAX_PEOPLE = 24
MAX_OBSERVATIONS = 16384
MAX_POLL_BYTES = 32768
MAX_OPTIONS = 12  # pinned worker internal/wa/polls.go
MAX_SELECTED_BYTES = MAX_OPTIONS * 65 - 1
MAX_TIMESTAMP = 253402300799  # Last second of year 9999 UTC.
TIMES = ('delivered_at', 'read_at', 'played_at')


def _varint(data, pos):
    value = 0
    for shift in range(0, 64, 7):
        if pos >= len(data) or (shift == 63 and data[pos] > 1):
            raise ValueError
        byte = data[pos]
        pos += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, pos
    raise ValueError


def _fields(data):
    """Read protobuf wire fields, never recursively interpret unknown data."""
    pos = 0
    while pos < len(data):
        tag, pos = _varint(data, pos)
        number, wire = divmod(tag, 8)
        if not 0 < number < 1 << 29:
            raise ValueError
        if wire == 0:
            value, pos = _varint(data, pos)
        elif wire in (1, 2, 5):
            if wire == 2:
                size, pos = _varint(data, pos)
            else:
                size = 8 if wire == 1 else 4
            if size > len(data) - pos:
                raise ValueError
            value = data[pos:pos+size] if wire == 2 else None
            pos += size
        else:
            raise ValueError
        yield number, value


def _text(value):
    if not isinstance(value, bytes) or not value:
        raise ValueError
    return value.decode('utf-8')


def _poll(blob):
    # waE2E.PollCreationMessage. Never export encKey, context, hashes or quiz answers.
    if not isinstance(blob, bytes):
        raise ValueError
    settings, names = {}, []
    for number, value in _fields(blob):
        if number == 3:
            if not isinstance(value, bytes) or len(names) == MAX_OPTIONS:
                raise ValueError
            name, = [_text(v) for field, v in _fields(value) if field == 1]
            names.append(name)
        elif number in (2, 4, 10):
            if number in settings or (number != 2 and not isinstance(value, int)):
                raise ValueError
            settings[number] = value
    if len(set(names)) != len(names) or len(names) < 2:
        raise ValueError
    hidden = bool(settings.get(10))
    options = [dict(name=n, votes=0) for n in names]
    if not hidden:
        for option in options:
            option['voters'] = []
    return dict(coverage='observed_only', question=_text(settings.get(2)), multiple=settings.get(4) != 1,
                anonymous=hidden, options=options, unknown_option_votes=0, truncated=False)


def _columns(db, table):
    return {row[1] for row in db.execute(f'PRAGMA table_info({table})')}


def _batch(keys):
    return 'WITH wanted(chat,mid) AS (VALUES ' + ','.join('(?,?)' for _ in keys) + ') ', [
        item for pair in keys for item in pair]


def _label(value):
    if (isinstance(value, str) and value.strip() and value.isprintable()
            and '@' not in value and sum(c.isdigit() for c in value) < 7):
        return value.strip()


def _vote(result, choices, selected, name, room):
    if selected == '':
        return 0  # withdrawal
    if not isinstance(selected, str) or not re.fullmatch(r'[0-9a-f]{64}(?:,[0-9a-f]{64}){0,11}', selected):
        raise ValueError
    shown = 0
    for choice in dict.fromkeys(selected.split(',')):
        option = choices.get(choice)
        if option is None:
            result['unknown_option_votes'] += 1
            continue
        option['votes'] += 1
        if not result['anonymous']:
            if name and shown < room:
                option['voters'].append(name)
                shown += 1
            else:
                result['truncated'] = True
    return shown


def _receipt(result, fields, name):
    if any(type(t) is not int or not 0 <= t <= MAX_TIMESTAMP for t in fields):
        raise ValueError
    person = {k: t for k, t in zip(TIMES, fields) if t}
    if not person:
        return
    for field in person:
        result[field.removesuffix('_at') + '_count'] += 1
    if len(result['participants']) < MAX_PEOPLE:
        if name:
            person['name'] = name
        result['participants'].append(person)
    else:
        result['truncated'] = True


def _observations(db, values, *, poll):
    """Use the worker's composite keys. Never expose a partially counted page."""
    if not values:
        return
    if poll:
        table, mid, who, required = 'poll_votes', 'poll_id', 'voter_jid', {'selected'}
        # A comma-separated list of at most 12 exact SHA-256 choices.
        details = f"CASE WHEN length(CAST(e.selected AS BLOB))<={MAX_SELECTED_BYTES} THEN e.selected END"
    else:
        table, mid, who, required = 'receipts', 'message_id', 'participant_jid', set(TIMES)
        details = ','.join(f"CASE WHEN typeof(e.{field})='integer' THEN e.{field} END" for field in TIMES)
    if not {'chat_jid', mid, who, *required} <= _columns(db, table):
        return
    labels = {'jid', 'name'} <= _columns(db, 'chats')
    join = f'LEFT JOIN chats c ON c.jid=e.{who}' if labels else ''
    label = "CASE WHEN length(CAST(c.name AS BLOB))<=128 THEN c.name END" if labels else 'NULL'
    prefix, params = _batch(values)
    # Bound total work even if a full page consists solely of large group polls.
    sql = prefix + f"""SELECT w.chat,w.mid,{label},{details}
        FROM wanted w CROSS JOIN {table} e ON e.chat_jid=w.chat AND e.{mid}=w.mid
        {join} LIMIT ?"""
    totals = {}
    choices = {}
    for key, value in values.items():
        if poll:
            try:
                totals[key] = result = _poll(value)
            except ValueError:
                continue
            choices[key] = {sha256(o['name'].encode()).hexdigest(): o for o in result['options']}
        else:
            totals[key] = dict(coverage='observed_only', delivered_count=0, read_count=0,
                               played_count=0, participants=[], truncated=False)
    shown = dict.fromkeys(values, 0)
    for index, (chat, message, raw_name, *fields) in enumerate(db.execute(sql, (*params, MAX_OBSERVATIONS+1))):
        if index == MAX_OBSERVATIONS:
            totals.clear()
            break
        key = chat, message
        if key not in totals:
            continue
        result = totals[key]
        name = _label(raw_name)
        try:
            if poll:
                shown[key] += _vote(result, choices[key], fields[0], name, MAX_PEOPLE-shown[key])
            else:
                _receipt(result, fields, name)
        except ValueError:
            del totals[key]
    for key in values:
        values[key] = totals.get(key)


def enrich(db, rows, *, receipts=False, polls=False):
    """Mutate only selected visible rows in the caller's read-only snapshot."""
    if not rows or not (receipts or polls):
        return
    if len(rows) > MAX_MESSAGES:
        raise ValueError('Message insight page too large')
    selected = {(row['chat_jid'], row.get('message_id') or row.get('id')): row for row in rows
                if row.get('chat_jid') and (row.get('message_id') or row.get('id'))}
    if not selected:
        return
    columns = _columns(db, 'messages')
    direction = 'm.from_me' if receipts and 'from_me' in columns else 'NULL'
    kind = 'm.media_type' if polls and 'media_type' in columns else 'NULL'
    blob = (f"CASE WHEN m.media_type='poll' AND typeof(m.media_ref)='blob' AND length(m.media_ref)<={MAX_POLL_BYTES} THEN m.media_ref END"
            if polls and {'media_type', 'media_ref'} <= columns else 'NULL')
    prefix, params = _batch(selected)
    outgoing, ballots = {}, {}
    for jid, mid, owner, media, raw in db.execute(prefix + f"""
        SELECT w.chat,w.mid,{direction},{kind},{blob} FROM wanted w
        JOIN messages m ON m.chat_jid=w.chat AND m.message_id=w.mid
        WHERE m.deleted=0 AND (m.expires_at=0 OR m.expires_at>unixepoch())""", params):
        if owner == 1:
            outgoing[jid, mid] = None
        if media == 'poll':
            ballots[jid, mid] = raw
    # Reserve room to flag unsupported observations even when detail exhausts the page.
    remaining = MAX_INSIGHT_BYTES - 80 * (len(outgoing) + len(ballots))
    for field, values in (('read_receipts', outgoing), ('poll_results', ballots)):
        try:
            _observations(db, values, poll=field == 'poll_results')
        except sqlite3.Error:
            values = dict.fromkeys(values)
        for key, result in values.items():
            if not isinstance(result, dict):
                result = dict(coverage='unavailable')
            else:
                size = len(json.dumps(result))
                if size > remaining:
                    result = dict(coverage='unavailable', truncated=True)
                else:
                    remaining -= size
            selected[key][field] = result
