"""HA-owned wake destination. Credentials are confined to the private registry."""
from contextlib import closing
from http.client import HTTPSConnection
import json
import secrets
from threading import Lock
from http.client import HTTPException
import re
from urllib.parse import urlsplit


def settings(accounts):
    with closing(accounts.connect()) as db:
        return db.execute("SELECT mode,url,secret FROM responder WHERE id=1").fetchone() or ('dot','','')


class FormError(ValueError):
    """Safe, field-specific message suitable for display."""


def validate(mode, url, secret):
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
    return url,secret


_settings_lock = Lock()


def save(accounts, mode, url, secret):
    url,secret = validate(mode,url,secret)
    with _settings_lock, closing(accounts.connect()) as db, db:
        current,stored_url,stored_key,accepted = db.execute(
            'SELECT mode,url,secret,accepted_id FROM responder WHERE id=1').fetchone() or ('dot','','','')
        if stored_url and url:
            raise FormError('Revoke the saved webhook before replacing it.')
        if mode == 'dot':
            url,secret = stored_url,stored_key
        else:
            url,secret = (url,secret) if url else (stored_url,stored_key)
            if not url:
                raise FormError('Enter the webhook URL and key before activation.')
            if current != 'grok' or not accepted:
                accepted = 'ha-'+secrets.token_hex(12)
                try:
                    post_webhook(url,secret,dict(kind='connectivity_check',test_id=accepted))
                except (OSError,HTTPException):
                    raise FormError('Webhook acceptance unconfirmed') from None
        if current!=mode:
            from assignments import changed
            changed(db)
        db.execute('INSERT OR REPLACE INTO responder(id,mode,url,secret,accepted_id) VALUES(1,?,?,?,?)',
                   (mode,url,secret,accepted))


def revoke(accounts):
    with _settings_lock, closing(accounts.connect()) as db, db:
        from assignments import RESPONDER
        removed = db.execute("DELETE FROM automation_assignments WHERE key=? AND selection='grok'",(RESPONDER,)).rowcount
        if removed or db.execute("SELECT 1 FROM responder WHERE id=1 AND mode='grok'").fetchone():
            from assignments import changed
            changed(db)
        db.execute('DELETE FROM responder WHERE id=1')


def invocation_payload(account, marker, event_ref, caller_kind):
    if caller_kind not in ('owner', 'member'):
        raise ValueError('Unknown invocation caller')
    payload = dict(account_ref=account, marker=marker, kind='whatsapp_invocation',
                   caller_kind=caller_kind)
    if event_ref:
        payload['event_ref'] = event_ref
    elif caller_kind == 'member':
        raise ValueError('Member invocation requires verified event reference')
    if caller_kind == 'member':
        payload['rules_tool'] = 'member_invocation_rules'
    return payload


def publish(accounts, ref, marker, event_ref, slack, *, generation=None):
    from assignments import effective_owner, RESPONDER
    with closing(accounts.connect()) as db:
        db.execute('BEGIN')
        mode,url,secret = db.execute('SELECT mode,url,secret FROM responder WHERE id=1').fetchone() or ('dot','','')
        owner = None
        if marker.startswith('DOT-WA-INVOKE '):
            mode = effective_owner(db,RESPONDER,mode)
            if mode == 'grok' and event_ref and generation:
                owner = db.execute('SELECT name FROM accounts WHERE ref=? AND request_key=? '
                                   'AND ref NOT IN (SELECT ref FROM deleting)',(ref,generation)).fetchone()
        elif marker.startswith('DOT-WA-ACTIVITY'):
            mode = effective_owner(db,'whatsapp-live-events',mode)
    if mode == 'dot':
        return slack()
    payload = {'account_ref':ref,'marker':marker,'kind':'whatsapp_signal'}
    if marker.startswith('DOT-WA-INVOKE '):
        payload = invocation_payload(ref,marker,event_ref,'owner')
        if owner:
            payload['owner_name'] = owner[0]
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
    with closing(server.accounts.connect()) as db:
        mode,configured,accepted = db.execute("SELECT mode,url!='',accepted_id FROM responder WHERE id=1").fetchone() or ('dot',False,'')
    choices = ''.join(f'<label><input type="radio" name="mode" value="{value}" {"checked" if (selected or mode)==value else ""}> {name}</label>'
                      for value,name in [('dot','Dot · Slack'),('grok','GrokBot · Webhook')])
    active = 'GrokBot' if mode == 'grok' else 'Dot'
    alert = f'<p role="alert">{tr(str(error))}</p>' if error else ''
    from assignments import preview
    impact = preview(server,tr)
    opened = " open" if error else ""
    token = f'<input type="hidden" name="token" value="{server.form_token}">'
    if configured:
        status = ('Accepted and active' if mode=='grok' and accepted else
                  'Webhook configured' if mode=='grok' else 'Webhook saved · inactive')
        indicator = '<span class="active-dot" aria-hidden="true"></span>' if mode=='grok' and accepted else ''
        fields = f'<p role="status">{indicator}{tr(status)}</p>'
        if accepted:
            fields += f'<small dir="ltr">{accepted}</small>'
        revoke_control = (f'<button type="button" class="remove" popovertarget="revoke-webhook">{tr("Revoke")}</button>'
            f'<div popover id="revoke-webhook" role="dialog" aria-labelledby="revoke-webhook-title">'
            f'<h2 id="revoke-webhook-title">{tr("Revoke Grok webhook?")}</h2>'
            f'<p>{tr("Home Assistant will remove the saved credentials and route future triggers to Dot.")}</p>'
            f'<form action="responder-revoke" method="post">{token}<div class="actions">'
            f'<button type="button" popovertarget="revoke-webhook" popovertargetaction="hide">{tr("Cancel")}</button>'
            f'<button class="remove" name="confirm" value="yes">{tr("Confirm revocation")}</button></div></form></div>')
    else:
        fields = (f'<label>{tr("Routine webhook URL")}<input type="url" name="url" autocomplete="off"></label>'
                  f'<label>{tr("Webhook bearer key")}<input type="password" name="secret" autocomplete="new-password"></label>')
        revoke_control = ''
    return (f'<details id="responder-settings" class="panel responder-settings"{opened}><summary>{tr("WhatsApp responder")} · {active}</summary>'
            f'<form action="responder" method="post" class="responder-form">{token}{alert}<div class="page-actions">{choices}</div>{impact}'
            f'<div class="grok-credentials">{fields}</div><button>{tr("Save")}</button></form>{revoke_control}</details>')
