"""Execute a compiled message search inside the account's read-only archive reader."""
import json
import time

from chat_alias import CHAT
from search_sql import COLUMNS, parse_sql, search_fold

MAX_TEXT = 4096
MAX_PAGE_BYTES = 110000


def _thread_cte(constraints):
    # One authorized chat. Both ends must be visible, so missing parents
    # cannot join orphaned branches. UNION terminates cycles and forks.
    return """WITH RECURSIVE nodes(id,parent) AS (
        SELECT m.message_id, m.reply_to FROM messages m WHERE """ + ' AND '.join(constraints) + """
          AND m.message_id <> ''
    ), thread(id) AS (
        SELECT id FROM nodes WHERE id=?
        UNION
        SELECT n.id FROM nodes n JOIN thread t ON n.parent=t.id
        UNION
        SELECT p.id FROM thread t JOIN nodes n ON n.id=t.id JOIN nodes p ON p.id=n.parent
    ), """


def search(db, request):
    args, scope = request['filters'], request['scope']
    plan = parse_sql(args.get('sql', 'SELECT * FROM messages'))
    columns, group = plan['columns'], plan['group']
    columns = list(COLUMNS) if columns == ['*'] else columns
    db.create_function('search_fold', 1, search_fold, deterministic=True)
    db.create_function('valid_chat', 1, lambda jid: int(isinstance(jid, str) and bool(CHAT.fullmatch(jid))))
    now = int(time.time())
    constraints = ['m.deleted=0', '(m.expires_at=0 OR m.expires_at>?)',
                   'm.timestamp<=?']
    values = [now, now]
    if scope['allowed'] is None:
        constraints.append('valid_chat(m.chat_jid)')
    else:
        constraints.append('m.chat_jid IN (SELECT value FROM json_each(?))')
        values.append(json.dumps(scope['allowed']))
    if scope['excluded']:
        constraints.append('m.chat_jid NOT IN (SELECT value FROM json_each(?))')
        values.append(json.dumps(scope['excluded']))
    watermark, after, sent = request.get('position') or (
        db.execute('SELECT coalesce(max(m.seq),0) FROM messages m WHERE ' +
                   ' AND '.join(constraints), values).fetchone()[0], None, 0)
    constraints.append('m.seq<=?')
    values.append(watermark)
    prefix = 'WITH '
    if 'thread_id' in args:
        if len(scope['allowed'] or ()) != 1:
            raise ValueError('Thread lookup requires one authorized chat.')
        prefix = _thread_cte(constraints)
        values = [*values, args['thread_id'], *values]
        constraints.append('m.message_id IN (SELECT id FROM thread)')
    for field, expression in [('reply_to','m.reply_to=?'), ('since','m.timestamp>=?'), ('until','m.timestamp<?'),
                              ('sender_jid','m.sender_jid=?'), ('media_type',"coalesce(m.media_type,'')=?"),
                              ('from_me','m.from_me=?')]:
        if field in args:
            constraints.append(expression)
            values.append(args[field])
    mode = args.get('mode','contains')
    if mode == 'words':
        constraints.append('m.seq IN (SELECT rowid FROM messages_fts WHERE messages_fts MATCH ?)')
        values.append(' AND '.join('"' + word.replace('"','""') + '"' for word in args['query'].split()))
    elif 'query' in args:
        for term in args['query'].split() if mode == 'all' else [args['query']]:
            constraints.append("instr(search_fold(coalesce(m.text,'')),?)>0")
            values.append(search_fold(term))
    for term in args.get('exclude', []):
        constraints.append("instr(search_fold(coalesce(m.text,'')),?)=0")
        values.append(search_fold(term))
    # Only compiler-selected identifiers and operators enter the statement. User
    # predicates are a separate AND term outside the server-owned scope.
    sql = prefix + """visible AS (
        SELECT m.seq,m.chat_jid,coalesce(m.sender_jid,'') AS sender_jid,
               date(m.timestamp,'unixepoch') AS day,m.timestamp,m.message_id AS id,
               coalesce(m.reply_to,'') AS reply_to,
               coalesce(m.text,'') AS text,coalesce(m.media_type,'') AS media_type,m.from_me
        FROM messages m WHERE """ + ' AND '.join(constraints) + ') '
    fields = ['count(*) AS count' if c == 'count' else c for c in columns]
    counting = 'count' in columns
    if not counting:
        fields.extend(['timestamp AS _ts','seq AS _seq'])
    sql += 'SELECT ' + ','.join(fields) + ' FROM visible WHERE (' + plan['where'] + ')'
    values.extend(plan['params'])
    if group:
        if after is not None:
            sql += ' AND ' + group + ' > ?'
            values.append(after)
        sql += ' GROUP BY ' + group + ' ORDER BY ' + group
    elif not counting:
        if after is not None:
            sql += ' AND (timestamp,seq)<(?,?)'
            values.extend(after)
        sql += ' ORDER BY timestamp DESC,seq DESC'
    remaining = plan['limit'] - sent if plan['limit'] else None
    limit = min(request['limit'], remaining) if remaining is not None else request['limit']
    rows, size, position = [], 0, None
    cursor = db.execute(sql + ' LIMIT ?', (*values, limit+1))
    names = [col[0] for col in cursor.description]
    for data in cursor:
        row = dict(zip(names, data))
        if not counting:
            key = [row.pop('_ts'), row.pop('_seq')]
        elif group:
            key = row[group]
        if 'text' in row and len(row['text']) > MAX_TEXT:
            row['text'] = row['text'][:MAX_TEXT]
            row['text_truncated'] = True
        if 'from_me' in row:
            row['from_me'] = bool(row['from_me'])
        size += len(json.dumps(row))
        if len(rows) == limit or (rows and size > MAX_PAGE_BYTES):
            if remaining is None or len(rows) < remaining:
                position = [watermark, after, sent+len(rows)]
            break
        rows.append(row)
        if group or not counting:
            after = key
    from message_options import attach
    attach(db, rows, args)
    return dict(rows=rows, position=position)
