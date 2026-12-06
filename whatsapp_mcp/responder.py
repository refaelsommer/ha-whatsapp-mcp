"""HA-owned wake destination. Credentials are confined to the private registry."""
from contextlib import closing
from http.client import HTTPSConnection
import json
import re
from urllib.parse import urlsplit


def settings(accounts):
    with closing(accounts.connect()) as db:
        return db.execute("SELECT mode,url,secret FROM responder WHERE id=1").fetchone() or ('dot','','')


def save(accounts, mode, url, secret, *, preserve_mode=False):
    if mode not in ('dot','grok'):
        raise ValueError('Invalid responder')
    if url or secret:
        parsed = urlsplit(url)
        if (parsed.scheme != 'https' or not re.fullmatch(r'(?:(?:[a-z0-9-]+\.)*(?:grok\.com|x\.ai|cursor\.com)|api2\.cursor\.sh)', parsed.netloc)
                or not parsed.path.strip('/') or parsed.fragment or not url.isascii() or any(c.isspace() for c in url)
                or not re.fullmatch(r'[!-~]{1,1024}', secret)):
            raise ValueError('Enter the routine HTTPS URL and bearer key together.')
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        current,stored_url,stored_key = db.execute('SELECT mode,url,secret FROM responder WHERE id=1').fetchone() or ('dot','','')
        if preserve_mode:
            mode = current
        if not url:
            url,secret = stored_url,stored_key
        if preserve_mode and not url:
            raise ValueError('Webhook required')
        if mode == 'grok' and not url:
            raise ValueError('Configure the GrokBot webhook before activation.')
        db.execute('INSERT OR REPLACE INTO responder VALUES(1,?,?,?)',(mode,url,secret))
    return url,secret


def publish(accounts, ref, marker, event_ref, slack):
    mode,url,secret = settings(accounts)
    if mode == 'dot':
        return slack()
    payload = {'account_ref':ref,'marker':marker,'kind':'whatsapp_signal'}
    if marker.startswith('DOT-WA-INVOKE '):
        payload['kind'] = 'whatsapp_invocation'
        if event_ref:
            payload['event_ref'] = event_ref
    post_webhook(url,secret,payload)


def post_webhook(url,secret,payload):
    parsed = urlsplit(url)
    with closing(HTTPSConnection(parsed.hostname, timeout=8)) as conn:
        conn.request('POST',parsed.path + ('?' + parsed.query if parsed.query else ''),
                     body=json.dumps(payload).encode(),headers={'Content-Type':'application/json',
                     'Authorization':'Bearer '+secret})
        if conn.getresponse().status != 200:
            raise OSError('GrokBot webhook rejected the wake')


def panel(server,tr):
    mode,url,_ = settings(server.accounts)
    choices = ''.join(f'<label><input type="radio" name="mode" value="{value}" {"checked" if mode==value else ""}> {name}</label>'
                      for value,name in [('dot','Dot · Slack'),('grok','GrokBot · Webhook')])
    active = 'GrokBot' if mode == 'grok' else 'Dot'
    return (f'<details class="panel responder-settings"><summary>{tr("Active responder")} · {active}</summary><form action="responder" method="post" class="responder-form">'
            f'<input type="hidden" name="token" value="{server.form_token}"><div class="page-actions">{choices}</div>'
            f'<div class="grok-credentials"><p>{tr("Webhook")} · {tr("Configured" if url else "Not configured")}</p>'
            f'<label>{tr("Routine webhook URL")}<input type="url" name="url" autocomplete="off"></label>'
            f'<label>{tr("Webhook bearer key")}<input type="password" name="secret" autocomplete="new-password"></label>'
            f'<p>{tr("Leave both fields empty to keep the saved webhook.")}</p><button type="submit" formaction="webhook-check">{tr("Save and test webhook only")}</button></div><button>{tr("Save responder")}</button></form></details>')
