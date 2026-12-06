"""Named, independently revocable credentials for the shared MCP listener."""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
import re
import secrets


class DotTokens:
    def __init__(self, accounts):
        self.accounts = accounts
        with closing(accounts.connect()) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS dot_tokens (id TEXT PRIMARY KEY, label TEXT NOT NULL, '
                       'digest TEXT UNIQUE, created INTEGER NOT NULL, revoked INTEGER)')

    def create(self, label):
        if not isinstance(label,str) or not 1 <= len(label.strip()) <= 80 or not label.isprintable():
            raise ValueError('Enter a token name of up to 80 characters')
        label = label.strip()
        secret = 'dot_' + secrets.token_urlsafe(32)
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM dot_tokens WHERE label=? AND revoked IS NULL',(label,)).fetchone():
                raise ValueError('Choose a distinct name for this token')
            db.execute('INSERT INTO dot_tokens VALUES (?,?,?,unixepoch(),NULL)',
                       (secrets.token_hex(16),label,sha256(secret.encode()).hexdigest()))
        return secret

    def accepts(self, authorization):
        if not re.fullmatch(rb'Bearer dot_[A-Za-z0-9_-]{43}', authorization):
            return False
        with closing(self.accounts.connect()) as db:
            return db.execute('SELECT 1 FROM dot_tokens WHERE digest=? AND revoked IS NULL',
                              (sha256(authorization[7:]).hexdigest(),)).fetchone() is not None

    def revoke(self, key):
        with closing(self.accounts.connect()) as db, db:
            if not db.execute('UPDATE dot_tokens SET revoked=unixepoch(),digest=NULL WHERE id=? AND revoked IS NULL',
                              (key,)).rowcount:
                raise ValueError('Token is already revoked or unavailable')

    def panel(self, csrf, tr=str):
        hidden=f'<input type="hidden" name="token" value="{escape(csrf)}">'
        output=[f'<section class="panel"><h2>{tr("API tokens")}</h2><p>{tr("Create a separate token for each app or AI agent that connects to this MCP server.")}</p><form method="post" action="dot-token-create">{hidden}'
                f'<label>{tr("Token name")}<input required maxlength="80" name="label" autocomplete="off"></label>'
                f'<button>{tr("Create token")}</button></form><p>{tr("Each token can use the shared plugin’s approved tools and accounts.")}</p></section>']
        with closing(self.accounts.connect()) as db:
            for key,label,created,revoked in db.execute('SELECT id,label,created,revoked FROM dot_tokens ORDER BY created DESC,id'):
                date=datetime.fromtimestamp(created,timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
                action=(f'<details><summary>{tr("Revoke token")}</summary><form method="post" action="dot-token-revoke">{hidden}'
                        f'<input type="hidden" name="id" value="{escape(key)}"><button>{tr("Confirm revocation")}</button></form></details>')
                output.append(f'<article class="panel"><h2>{escape(label)}</h2><p>Created {date} · '
                              +tr('Revoked' if revoked is not None else 'Active')+'</p>'
                              +(action if revoked is None else '')+'</article>')
        return ''.join(output)
