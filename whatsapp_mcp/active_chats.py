"""Read-only activity summaries over the currently authorized worker archive."""
from collections import OrderedDict
from datetime import datetime
from threading import Lock
import hashlib
import hmac
import json
import re
import time

NAME = 'list_active_chats'
PAGE_LIMIT = 50
WINDOW_SECONDS = 31 * 86400
STAMP = dict(anyOf=[dict(type='integer', minimum=0), dict(type='string', maxLength=32)])
FIELDS = dict(since=STAMP, until=STAMP, direction=dict(type='string', enum=['any','received','sent']),
              include_groups=dict(type='boolean'), include_direct=dict(type='boolean'),
              limit=dict(type='integer', minimum=1, maximum=PAGE_LIMIT),
              cursor=dict(type='string', maxLength=160))


def _seconds(value):
    if type(value) is int:
        return value
    if not isinstance(value, str) or not re.fullmatch(
            r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.0{1,6})?(?:Z|[+-]\d\d:\d\d)', value):
        raise ValueError
    try:
        return int(datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp())
    except (OverflowError, OSError):
        raise ValueError from None


def filters(args):
    since, until = _seconds(args.get('since')), _seconds(args.get('until'))
    direction = args.get('direction', 'any')
    groups, direct = args.get('include_groups', True), args.get('include_direct', True)
    limit = args.get('limit', PAGE_LIMIT)
    cursor = args.get('cursor', '')
    if (set(args)-FIELDS.keys() or not 0 <= since < until <= int(time.time())+1
            or until-since > WINDOW_SECONDS or direction not in ('any', 'received', 'sent')
            or type(groups) is not bool or type(direct) is not bool or not (groups or direct)
            or type(limit) is not int or not 1 <= limit <= PAGE_LIMIT
            or not isinstance(cursor, str) or len(cursor)>160):
        raise ValueError
    return dict(since=since, until=until, direction=direction, include_groups=groups, include_direct=direct)


def page(args, query, permitted, scan_limit, route, token, alias, archive):
    jids = sorted(set(permitted))
    limit = args.get('limit', PAGE_LIMIT)
    binding = json.dumps([NAME, route, query, scan_limit, jids], sort_keys=True).encode()

    def sign(jid):
        digest = hmac.new(token.encode(), binding + b'\0' + jid.encode(), hashlib.sha256)
        return jid + ':' + digest.hexdigest()

    cursor = args.get('cursor', '')
    after = cursor.partition(':')[0]
    if cursor and (after not in jids or not cursor.isascii() or not hmac.compare_digest(sign(after), cursor)):
        raise ValueError
    rows = archive(dict(operation=NAME, permitted_jids=jids, scan_limit=scan_limit,
                        after=after, limit=limit+1, **query))
    allowed = set(jids)
    for row in rows:
        jid = row['chat_jid']
        if jid not in allowed or jid <= after:
            raise ValueError
        row['alias'] = alias(jid)
        after = jid
    return dict(chats=rows[:limit], next_cursor=sign(rows[limit-1]['chat_jid']) if len(rows)>limit else None,
                coverage='observed_archive', scan_limit=scan_limit, **query)


class GroupCounts:
    """One in-memory cache per bound account endpoint. Never cache roster data."""
    MAX_GROUPS = 1024
    TTL_SECONDS = 3600

    def __init__(self):
        self.lock = Lock()
        self.entries = OrderedDict()

    def observe(self, route, jid, response):
        if not jid.endswith('@g.us') or response.get('isError'):
            return
        data = response.get('structuredContent')
        group = data.get('group') if isinstance(data, dict) else None
        if not isinstance(group, dict) or group.get('jid') != jid or group.get('truncated'):
            return
        members = group.get('members')
        if not isinstance(members, list) or not members:
            return
        identifiers = {m['jid'] for m in members if isinstance(m, dict) and isinstance(m.get('jid'), str)
                       and re.fullmatch(r'[0-9]+@(?:lid|s\.whatsapp\.net)', m['jid'])}
        if len(identifiers) != len(members):
            return
        key = route, jid
        with self.lock:
            self.entries[key] = time.monotonic(), int(time.time()), len(members)
            self.entries.move_to_end(key)
            if len(self.entries) > self.MAX_GROUPS:
                self.entries.popitem(last=False)

    def project(self, route, rows, denied):
        with self.lock:
            now = time.monotonic()
            for row in rows:
                row.update(participant_count=None, participant_count_observed_at=None)
                jid = row['chat_jid']
                key = route, jid
                if jid in denied:
                    self.entries.pop(key, None)
                if key not in self.entries:
                    continue
                stamp, utc, count = self.entries[key]
                if now-stamp >= self.TTL_SECONDS:
                    del self.entries[key]
                else:
                    row.update(participant_count=count, participant_count_observed_at=utc)
