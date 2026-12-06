"""Read a single worker archive as its unprivileged account UID."""
import json
import re
import sqlite3
import sys
import unicodedata
from contextlib import closing


def query(db, args):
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
    if args['operation'] == 'resolve':
        db.create_function('nfc', 1, lambda s: unicodedata.normalize('NFC', s))
        db.create_function('chat_type', 1, lambda s: 'group' if re.fullmatch(r'[0-9]+(?:-[0-9]+)?@g\.us', s)
                           else 'contact' if re.fullmatch(r'[0-9]+@(?:lid|s\.whatsapp\.net)', s) else '')
        return [r[0] for r in db.execute(
            "SELECT jid FROM chats WHERE nfc(name)=? AND chat_type(jid) IN (?,?) LIMIT 2",
            (unicodedata.normalize('NFC', args['name']), args.get('chat_type', 'group'),
             args.get('chat_type', 'contact')))]
    return [dict(timestamp=ts, text=text) for ts, text in db.execute(
        "SELECT timestamp,substr(text,1,4096) FROM messages WHERE chat_jid=? AND deleted=0 "
        "AND timestamp BETWEEN ? AND ? AND (expires_at=0 OR expires_at>unixepoch()) "
        "ORDER BY timestamp DESC,seq DESC LIMIT ?", (args['jid'],args['since'],args['until'],args['limit']))]


if __name__ == '__main__':
    with closing(sqlite3.connect('file:whatsapp.db?mode=ro', uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        print(json.dumps(query(db, json.load(sys.stdin))))
