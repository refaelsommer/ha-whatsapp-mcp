"""HA-owned wake destination. Credentials are confined to the private registry."""
from contextlib import closing
from http.client import HTTPSConnection
import json
import re
from urllib.parse import urlsplit


def settings(accounts):
    with closing(accounts.connect()) as db:
        return db.execute("SELECT mode,url,secret FROM responder WHERE id=1").fetchone() or ('dot','','')


class FormError(ValueError):
    """Safe, field-specific message suitable for display."""


def save(accounts, mode, url, secret, *, preserve_mode=False):
    if mode not in ('dot','grok'):
        raise FormError('Select Dot or GrokBot.')
    url,secret = url.strip(),secret.strip()
    if url or secret:
        if not url:
            raise FormError('Paste the routine POST URL.')
        try:
            parsed = urlsplit(url)
            host = parsed.hostname or ''
            valid_host = re.fullmatch(r'(?:(?:[a-z0-9-]+\.)*(?:grok\.com|x\.ai|cursor\.com)|api2\.cursor\.sh)',host)
            valid_url = (parsed.scheme=='https' and parsed.netloc.lower() in (host,host+':443')
                         and parsed.path.strip('/') and not parsed.fragment and len(url)<=4096
                         and all(33<=ord(c)<=126 for c in url))
        except ValueError:
            valid_url = valid_host = False
        if not valid_url:
            raise FormError('Paste the complete HTTPS POST URL from the routine panel.')
        if not valid_host:
            raise FormError('Unsupported webhook host. Check the routine POST URL.')
        secret = re.sub(r'^(?:authorization:[ \t]*)?bearer[ \t]+','',secret,flags=re.I)
        if not re.fullmatch(r'[!-~]{1,4096}',secret) or secret.lower()=='bearer':
            raise FormError('Paste the webhook key or the complete Authorization: Bearer header.')
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        current,stored_url,stored_key = db.execute('SELECT mode,url,secret FROM responder WHERE id=1').fetchone() or ('dot','','')
        if preserve_mode:
            mode = current
        if not url:
            url,secret = stored_url,stored_key
        if preserve_mode and not url:
            raise FormError('Enter the webhook URL and key before testing.')
        if mode == 'grok' and not url:
            raise FormError('Enter the webhook URL and key before activation.')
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


def panel(server,tr,error=None,selected=None):
    mode,url,_ = settings(server.accounts)
    choices = ''.join(f'<label><input type="radio" name="mode" value="{value}" {"checked" if (selected or mode)==value else ""}> {name}</label>'
                      for value,name in [('dot','Dot · Slack'),('grok','GrokBot · Webhook')])
    active = 'GrokBot' if mode == 'grok' else 'Dot'
    alert = f'<p role="alert">{tr(str(error))}</p>' if error else ''
    opened = " open" if error else ""
    return (f'<details class="panel responder-settings"{opened}><summary>{tr("Active responder")} · {active}</summary><form action="responder" method="post" class="responder-form">'
            f'<input type="hidden" name="token" value="{server.form_token}">{alert}<div class="page-actions">{choices}</div>'
            f'<div class="grok-credentials"><p>{tr("Webhook")} · {tr("Configured" if url else "Not configured")}</p>'
            f'<label>{tr("Routine webhook URL")}<input type="url" name="url" autocomplete="off"></label>'
            f'<label>{tr("Webhook bearer key")}<input type="password" name="secret" autocomplete="new-password"></label>'
            f'<p>{tr("Leave both fields empty to keep the saved webhook.")}</p><button type="submit" formaction="webhook-check">{tr("Save and test webhook only")}</button></div><button>{tr("Save responder")}</button></form></details>')
