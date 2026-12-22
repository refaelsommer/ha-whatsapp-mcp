"""Compile the message-search SELECT dialect. Never forward caller SQL to SQLite."""
from datetime import date, datetime
import re
import unicodedata


MAX_SQL_CHARS = 4096
MAX_LIMIT = 500
MAX_PREDICATES = 24
MAX_DEPTH = 8
MAX_WILDCARDS = 32
COLUMNS = ('chat_jid', 'sender_jid', 'day', 'timestamp', 'id', 'reply_to', 'text', 'media_type', 'from_me')
GROUP_KEYS = ('chat_jid', 'sender_jid', 'day')
TOKEN = re.compile(r"\s+|[a-zA-Z_][a-zA-Z_0-9]*|[0-9]+|'(?:''|[^'])*'|!=|<>|<=|>=|[=<>(),*;]")
STAMP = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.0{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])')


# Bidi controls and Hebrew cantillation/vowel marks are not part of the search key.
_IGNORED = dict.fromkeys([0x061C, 0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A)])
_IGNORED.update(dict.fromkeys(code for code in range(0x0590, 0x0600)
                              if unicodedata.category(chr(code)).startswith('M')))


def search_fold(value):
    return unicodedata.normalize('NFC', value or '').casefold().translate(_IGNORED)


def _validate_text(value, *, pattern=False):
    key = search_fold(value)
    if pattern:
        if key.count('%') + key.count('_') > MAX_WILDCARDS:
            raise ValueError(f'Use at most {MAX_WILDCARDS} LIKE wildcards per pattern.')
        key = key.replace('%', '').replace('_', '')
    if not any(not c.isspace() and not unicodedata.category(c).startswith('M') for c in key):
        raise ValueError('Include searchable text in each text comparison.')


def _tokens(sql):
    if not isinstance(sql, str) or not 1 <= len(sql) <= MAX_SQL_CHARS or '\0' in sql:
        raise ValueError(f'Provide one SELECT of 1 to {MAX_SQL_CHARS} characters.')
    try:
        sql.encode('utf-8')
    except UnicodeError:
        raise ValueError('Use valid Unicode in the search.') from None
    pos = 0
    while pos < len(sql):
        match = TOKEN.match(sql, pos)
        if not match:
            raise ValueError(f'Unsupported SQL at character {pos + 1}. Use single quotes for text and omit comments.')
        token = match.group()
        if not token.isspace():
            yield token if token.startswith("'") else token.lower()
        pos = match.end()


class _Parser:
    def __init__(self, sql):
        self.tokens = _tokens(sql)
        self.current = next(self.tokens, None)
        self.params = []

    def take(self, token):
        if self.current != token:
            return False
        self.current = next(self.tokens, None)
        return True

    def require(self, token):
        if not self.take(token):
            raise ValueError(f'Expected {token.upper()} in a single SELECT from messages.')

    def column(self):
        name = self.current
        if name not in COLUMNS:
            raise ValueError('Use a supported message column from ' + ', '.join(COLUMNS) + '.')
        self.take(name)
        return name

    def number(self, maximum):
        raw = self.current
        if not raw or not raw.isdigit() or len(raw) > 12 or int(raw) > maximum:
            raise ValueError(f'Use an integer from 0 through {maximum}.')
        self.take(raw)
        return int(raw)

    def value(self, column):
        if column == 'from_me':
            if self.take('true'):
                return 1
            if self.take('false'):
                return 0
            return self.number(1)
        token = self.current
        if column == 'timestamp' and token and token.isdigit():
            return self.number(253402300799)
        if not token or not token.startswith("'"):
            raise ValueError('Use single-quoted text, UTC dates or RFC 3339 timestamps with an offset.')
        self.take(token)
        value = token[1:-1].replace("''", "'")
        if column == 'timestamp':
            if STAMP.fullmatch(value):
                try:
                    return int(datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp())
                except (ValueError, OverflowError, OSError):
                    pass
            raise ValueError('Use Unix seconds or a whole-second timestamp such as 2026-01-01T00:00:00Z.')
        if column == 'day':
            try:
                if date.fromisoformat(value).isoformat() == value:
                    return value
            except ValueError:
                pass
            raise ValueError('Use YYYY-MM-DD for the UTC day.')
        return value

    def predicate(self):
        if len(self.params) >= MAX_PREDICATES:
            raise ValueError(f'Use at most {MAX_PREDICATES} conditions.')
        column = self.column()
        if column == 'text' and self.current in ('like', 'not'):
            negate = self.take('not')
            self.require('like')
            value = self.value(column)
            _validate_text(value, pattern=True)
            self.params.append(value)
            op = 'NOT LIKE' if negate else 'LIKE'
            return f'search_fold(text) {op} search_fold(?)'
        op = self.current
        if op not in ('=', '<>', '!=') and not (
                column in ('timestamp', 'day') and op in ('<', '>', '<=', '>=')):
            raise ValueError('Use equality or inequality, LIKE on text, or range comparisons on timestamp and day.')
        self.take(op)
        value = self.value(column)
        self.params.append(value)
        if column == 'text':
            _validate_text(value)
            return f'search_fold(text) {op} search_fold(?)'
        return f'{column} {op} ?'

    def term(self, depth):
        if depth > MAX_DEPTH:
            raise ValueError(f'Use at most {MAX_DEPTH} levels of parentheses or NOT.')
        if self.take('not'):
            return f'(NOT {self.term(depth + 1)})'
        if self.take('('):
            expr = self.expression(depth + 1)
            self.require(')')
            return expr
        return self.predicate()

    def expression(self, depth=0):
        # Preserve SQL precedence with AND binding tighter than OR.
        expr = self.term(depth)
        while self.current in ('and', 'or'):
            op = self.current
            self.take(op)
            expr += ' ' + op.upper() + ' ' + self.term(depth)
        return '(' + expr + ')'

    def projection(self):
        if self.take('*'):
            return ['*']
        columns = []
        while True:
            if self.take('count'):
                self.require('(')
                self.require('*')
                self.require(')')
                name = 'count'
            else:
                name = self.column()
            if name in columns:
                raise ValueError('Select each column once.')
            columns.append(name)
            if not self.take(','):
                return columns

    def parse(self):
        self.require('select')
        columns = self.projection()
        self.require('from')
        self.require('messages')
        where = self.expression() if self.take('where') else '1'
        group = None
        if self.take('group'):
            self.require('by')
            group = self.column()
            if group not in GROUP_KEYS or columns != [group, 'count']:
                raise ValueError('Select the group key followed by COUNT(*) and group by chat_jid, sender_jid or day.')
        elif 'count' in columns and columns != ['count']:
            raise ValueError('Use COUNT(*) alone or include a matching GROUP BY.')
        if self.take('order'):
            if 'count' in columns:
                raise ValueError('Omit ORDER BY for counts.')
            self.require('by')
            self.require('timestamp')
            self.require('desc')
        limit = None
        if self.take('limit'):
            limit = self.number(MAX_LIMIT)
            if not limit:
                raise ValueError('LIMIT must be positive.')
        self.take(';')
        if self.current is not None:
            raise ValueError('Unsupported trailing SQL. Use one SELECT without aliases, joins or OFFSET.')
        return dict(where=where, params=self.params, columns=columns, group=group, limit=limit)


def parse_sql(sql):
    """Return a bounded projection and parameterized filter for an already scoped relation."""
    return _Parser(sql).parse()
