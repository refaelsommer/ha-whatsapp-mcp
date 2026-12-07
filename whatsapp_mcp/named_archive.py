"""Read a single worker archive as its unprivileged account UID."""
from difflib import SequenceMatcher
import heapq
import json
import re
import sqlite3
import sys
import unicodedata
from contextlib import closing


def name_words(value):
    folded = unicodedata.normalize('NFKD', value.casefold())
    return re.findall(r'[^\W_]+', ''.join(c for c in folded if not unicodedata.combining(c)))


def ranked_names(db, args):
    words = name_words(args['name'])
    key = ' '.join(sorted(words))
    if len(key) < 3:
        return []
    def candidates():
        for jid, label in db.execute("SELECT jid,name FROM chats WHERE name IS NOT NULL"):
            kind = ('group' if re.fullmatch(r'[0-9]+(?:-[0-9]+)?@g\.us',jid) else
                    'contact' if re.fullmatch(r'[0-9]+@(?:lid|s\.whatsapp\.net)',jid) else None)
            if not kind or args.get('chat_type',kind) != kind or not isinstance(label,str):
                continue
            # Only suggest display labels. Never surface a phone number or network address.
            if len(label)>256 or '@' in label or re.search(r'(?:\d[ .()+-]*){7}',label):
                continue
            tokens = name_words(label)
            other = ' '.join(sorted(tokens))
            if not other:
                continue
            ratio = SequenceMatcher(None,key,other,autojunk=False).ratio()
            if key == other:
                score = 1.0
            elif set(words) <= set(tokens):
                score = max(0.83,ratio)
            elif len(key)>=4 and any(t.startswith(key) for t in tokens):
                score = max(0.78,ratio)
            elif len(key)>=5 and len(other)>=5:
                score = ratio
            else:
                continue
            if score >= 0.76:
                yield (score,label,kind,jid)
    return heapq.nlargest(3,candidates())


def query(db, args):
    if args['operation'] == 'chat_label':
        row = db.execute('SELECT name FROM chats WHERE jid=?',(args['jid'],)).fetchone()
        return row[0] if row else None
    if args['operation'] == 'source_deleted':
        return bool(db.execute('SELECT 1 FROM messages WHERE chat_jid=? AND message_id=? AND deleted=1',
                               (args['jid'],args['message_id'])).fetchone())
    if args['operation'] == 'verify_invocation':
        # Called internally after an account-bound source event and route check.
        kind = args['kind']
        if kind not in ('new', 'edit'):
            return {'verified': False}
        row = db.execute(
            "SELECT text,timestamp,edited_at,EXISTS(SELECT 1 FROM messages AS later "
            "WHERE later.chat_jid=m.chat_jid AND (later.timestamp>m.timestamp OR "
            "(later.timestamp=m.timestamp AND later.seq>m.seq)) AND later.deleted=0 "
            "AND (later.expires_at=0 OR later.expires_at>unixepoch())) "
            "FROM messages AS m WHERE chat_jid=? AND message_id=? AND from_me=? AND (? IS NULL OR sender_jid=?) AND forwarded=0 "
            "AND deleted=0 AND (expires_at=0 OR expires_at>unixepoch())",
            (args['jid'], args['message_id'],int('participant' not in args),args.get('participant'),args.get('participant'))).fetchone()
        if not row:
            deleted = db.execute('SELECT 1 FROM messages WHERE chat_jid=? AND message_id=? AND deleted=1',
                                 (args['jid'],args['message_id'])).fetchone()
            return {'verified': False, 'deleted': True} if deleted else {'verified': False}
        text, timestamp, edited_at, later = row
        source_time = edited_at if kind == 'edit' else timestamp
        if (kind == 'new' and (edited_at or timestamp != args['source_seconds'])
                or kind == 'edit' and edited_at and edited_at > args['source_seconds']):
            return {'verified': False, 'superseded': True}
        if (source_time != args['source_seconds'] or (kind == 'new' and edited_at)
                or (kind == 'edit' and not edited_at) or not isinstance(text, str)):
            return {'verified': False}
        folded = text.strip().lower()
        if (folded.startswith('🤖') or 'codex-dot-test' in folded or 'dot-ha-test' in folded
                or not any(name.strip().lower() in folded for name in args['names'] if name.strip())):
            return {'verified': False}
        result = {'verified': True, 'later_message': bool(later)}
        if args.get('include_source_text') is True:
            result['source_text'] = text
            if args.get('include_group_name') is True and args['jid'].endswith('@g.us'):
                label = query(db, dict(operation='chat_label', jid=args['jid']))
                if isinstance(label,str) and label.strip():
                    result['source_group_name'] = label
        return result
    if args['operation'] == 'rank_outgoing_chats':
        rows = []
        for jid in sorted(set(args['permitted_jids'])):
            count, oldest, scanned = db.execute(
                'SELECT coalesce(sum(from_me=1 AND timestamp>=? AND timestamp<?),0),min(timestamp),count(*) '
                'FROM (SELECT timestamp,from_me FROM messages WHERE chat_jid=? AND deleted=0 '
                'AND (expires_at=0 OR expires_at>unixepoch()) ORDER BY timestamp DESC,seq DESC LIMIT ?)',
                (args['since'],args['until'],jid,args['limit'])).fetchone()
            label = db.execute('SELECT name FROM chats WHERE jid=?',(jid,)).fetchone()
            rows.append(dict(chat_jid=jid,name=label[0] if label else None,count=count,
                             limited=scanned==args['limit'] and oldest>=args['since']))
        return sorted(rows,key=lambda row:-row['count'])
    if args['operation'] == 'all_chat_ids':
        return [jid for (jid,) in db.execute('SELECT jid FROM chats') if
                re.fullmatch(r'[0-9]+(?:-[0-9]+)?@g\.us|[0-9]+@(?:lid|s\.whatsapp\.net)',jid)]
    if args['operation'] == 'list_approved':
        allowed = args['permitted_jids']
        if not allowed:
            return []
        placeholders = ','.join('?' for _ in allowed)
        db.create_function('name_key', 1, lambda value: unicodedata.normalize('NFC', value or '').casefold())
        needle = unicodedata.normalize('NFC', args['query']).casefold()
        return [dict(chat_jid=jid, name=name) for jid, name in db.execute(
            f"SELECT jid,name FROM chats WHERE jid IN ({placeholders}) AND instr(name_key(name),?)>0 "
            "ORDER BY name_key(name),jid LIMIT ?", (*allowed, needle, args['limit']))]
    if args['operation'] == 'ranked_names':
        return ranked_names(db,args)
    if args['operation'] == 'resolve':
        db.create_function('nfc', 1, lambda s: unicodedata.normalize('NFC', s))
        db.create_function('chat_type', 1, lambda s: 'group' if re.fullmatch(r'[0-9]+(?:-[0-9]+)?@g\.us', s)
                           else 'contact' if re.fullmatch(r'[0-9]+@(?:lid|s\.whatsapp\.net)', s) else '')
        return [r[0] for r in db.execute(
            "SELECT jid FROM chats WHERE nfc(name)=? AND chat_type(jid) IN (?,?) LIMIT 2",
            (unicodedata.normalize('NFC', args['name']), args.get('chat_type', 'group'),
             args.get('chat_type', 'contact')))]
    columns = {r[1] for r in db.execute('PRAGMA table_info(messages)')}
    direction = 'm.from_me' if 'from_me' in columns else 'NULL'
    participant = 'm.sender_jid' if 'sender_jid' in columns else 'NULL'
    seek = ''
    params = [args['jid'],args['since'],args['until']]
    if args.get('cursor'):
        seek = ' AND (m.timestamp,m.seq)<(?,?)'
        params.extend(map(int,args['cursor'].split(':')))
    rows = db.execute(f"""
        SELECT m.seq,m.timestamp,substr(m.text,1,4096),{direction},c.name
        FROM messages m LEFT JOIN chats c ON c.jid=CASE
            WHEN {direction}=0 AND m.chat_jid LIKE '%@g.us' THEN {participant}
            WHEN {direction}=0 THEN m.chat_jid END
        WHERE m.chat_jid=? AND m.deleted=0 AND m.timestamp BETWEEN ? AND ?
        AND (m.expires_at=0 OR m.expires_at>unixepoch())
        {seek} ORDER BY m.timestamp DESC,m.seq DESC LIMIT ?""", (*params,args['limit']))
    messages = []
    for seq, ts, text, outgoing, label in rows:
        message = dict(timestamp=ts,text=text)
        if args.get('paged'):
            message['cursor'] = f'{ts}:{seq}'
        if outgoing in (0,1):
            message['from_me'] = bool(outgoing)
        if isinstance(label,str) and label.strip() and '@' not in label and not re.search(r'(?:\d[ .()+-]*){7}',label):
            message['sender_name'] = label
        messages.append(message)
    return messages


if __name__ == '__main__':
    with closing(sqlite3.connect('file:whatsapp.db?mode=ro', uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        print(json.dumps(query(db, json.load(sys.stdin))))
