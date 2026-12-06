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
            db.execute('BEGIN IMMEDIATE')
            db.execute('CREATE TABLE IF NOT EXISTS dot_tokens (id TEXT PRIMARY KEY, label TEXT NOT NULL, '
                       'digest TEXT UNIQUE, created INTEGER NOT NULL, revoked INTEGER)')

            if 'suffix' not in {row[1] for row in db.execute('PRAGMA table_info(dot_tokens)')}:
                db.execute('ALTER TABLE dot_tokens ADD COLUMN suffix TEXT')

    def create(self, label):
        if not isinstance(label,str) or not 1 <= len(label.strip()) <= 80 or not label.isprintable():
            raise ValueError('Enter a token name of up to 80 characters')
        label = label.strip()
        secret = 'wamcp_' + secrets.token_urlsafe(32)
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM dot_tokens WHERE label=? AND revoked IS NULL',(label,)).fetchone():
                raise ValueError('Choose a distinct name for this token')
            db.execute('INSERT INTO dot_tokens (id,label,digest,created,suffix) VALUES (?,?,?,unixepoch(),?)',
                       (secrets.token_hex(16),label,sha256(secret.encode()).hexdigest(),secret[-4:]))
        return secret

    def identity(self, authorization):
        if not re.fullmatch(rb'Bearer (?:wamcp|dot)_[A-Za-z0-9_-]{43}', authorization):
            return None
        with closing(self.accounts.connect()) as db:
            row = db.execute('SELECT label FROM dot_tokens WHERE digest=? AND revoked IS NULL',
                              (sha256(authorization[7:]).hexdigest(),)).fetchone()
        return row[0] if row else None

    def accepts(self, authorization):
        return self.identity(authorization) is not None

    def revoke(self, key):
        with closing(self.accounts.connect()) as db, db:
            if not db.execute('UPDATE dot_tokens SET revoked=unixepoch(),digest=NULL WHERE id=? AND revoked IS NULL',
                              (key,)).rowcount:
                raise ValueError('Token is already revoked or unavailable')

    def delete_revoked(self, key):
        with closing(self.accounts.connect()) as db, db:
            if not db.execute('DELETE FROM dot_tokens WHERE id=? AND revoked IS NOT NULL', (key,)).rowcount:
                raise ValueError('Only revoked tokens can be deleted')

    def panel(self, csrf, tr=str):
        hidden=f'<input type="hidden" name="token" value="{escape(csrf)}">'
        output=[f'<section class="panel"><h2>{tr("API tokens")}</h2><p>{tr("Create a separate token for each app or AI agent that connects to this MCP server.")}</p><form method="post" action="dot-token-create">{hidden}'
                f'<label>{tr("Token name")}<input required maxlength="80" name="label" autocomplete="off"></label>'
                f'<button>{tr("Create token")}</button></form><p>{tr("Each token can use the shared plugin’s approved tools and accounts.")}</p></section>']
        with closing(self.accounts.connect()) as db:
            for key,label,created,revoked,suffix in db.execute('SELECT id,label,created,revoked,suffix FROM dot_tokens ORDER BY revoked IS NOT NULL, created DESC,id'):
                date=datetime.fromtimestamp(created,timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
                action=(f'<details><summary>{tr("Revoke token")}</summary><form method="post" action="dot-token-revoke">{hidden}'
                        f'<input type="hidden" name="id" value="{escape(key)}"><button>{tr("Confirm revocation")}</button></form></details>')
                if revoked is not None:
                    action = (f'<details><summary>{tr("Delete token")}</summary><form method="post" action="dot-token-delete">{hidden}'
                              f'<input type="hidden" name="id" value="{escape(key)}"><button class="danger">{tr("Permanently delete token")}</button></form></details>')
                masked = f'<code dir="ltr">•••• {escape(suffix)}</code>' if suffix else '<code>••••</code>'
                output.append(f'<article class="panel"><h2>{escape(label)}</h2>{masked}<p>{tr("Created")} {date} · '
                              +tr('Revoked' if revoked is not None else 'Active')+'</p>'
                              +action+'</article>')
        return ''.join(output)


def confirmation(secret, label, tr, theme):
    nonce = secrets.token_urlsafe(24)
    page = f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{tr("API token created")} · WhatsApp MCP</title>{theme}<main class="token-confirmation">
<section class="panel"><h1>{tr("API token created")}</h1><strong>{escape(label)}</strong>
<p>{tr("Save this token in your client’s secure credential settings before leaving this page.")}</p>
<label for="new-token">{tr("API token")}</label>
<input id="new-token" type="password" dir="ltr" readonly autocomplete="off" spellcheck="false" value="{escape(secret)}">
<div class="token-actions"><button id="copy">{tr("Copy token")}</button>
<button class="secondary" id="reveal" aria-pressed="false" data-show="{tr("Show token")}" data-hide="{tr("Hide token")}">{tr("Show token")}</button></div>
<span role="status" id="copy-state" data-ok="{tr("Copied")}" data-manual="{tr("Token selected. Use your device’s Copy action.")}"></span>
</section><a class="back-button" href="settings">{tr("Back to Settings")}</a>
<script nonce="{nonce}">''' + """
const field = document.getElementById('new-token');
const toggle = document.getElementById('reveal');
function reveal(show) {
  field.type = show ? 'text' : 'password';
  toggle.textContent = show ? toggle.dataset.hide : toggle.dataset.show;
  toggle.setAttribute('aria-pressed', String(show));
}
toggle.onclick = () => reveal(field.type === 'password');
window.addEventListener('pagehide', () => { field.value = ''; });
window.addEventListener('pageshow', event => { if (event.persisted) location.replace('settings'); });
document.getElementById('copy').onclick = async () => {
  const status = document.getElementById('copy-state');
  try {
    await navigator.clipboard.writeText(field.value);
    status.textContent = status.dataset.ok;
  } catch {
    reveal(true);
    field.focus();
    field.select();
    status.textContent = status.dataset.manual;
  }
};
</script></main></html>"""
    return page, nonce
