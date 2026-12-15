"""HA-owned wake destination. Credentials are confined to the private registry."""
from invocation_identity import requester_identity
from contextlib import closing
from dataclasses import dataclass
import secrets
from threading import Lock
from http.client import HTTPException
import re
from urllib.parse import urlsplit

from responder_transport import post_webhook


@dataclass(frozen=True)
class ResponderStatus:
    mode: str
    configured: bool
    accepted: str
    assignment_revision: int
    handoff: str = ""

    @classmethod
    def read(cls, db):
        row = db.execute("""SELECT r.mode,r.url!='',r.accepted_id,w.revision,(SELECT sid || phase FROM context_switch)
            FROM (SELECT max(revision) AS revision FROM assignment_wakes) w
            LEFT JOIN responder r ON r.id=1""").fetchone()
        return cls(row[0] or 'dot', bool(row[1]), row[2] or '', row[3],row[4] or '')

    @property
    def review_stamp(self):
        return f'{self.assignment_revision}.{self.mode}.{int(self.configured)}.{self.accepted}.{self.handoff}'

    def check_review(self, stamp):
        if stamp is not None and stamp != self.review_stamp:
            raise SettingsChanged()


def settings(accounts):
    with closing(accounts.connect()) as db:
        return db.execute("SELECT mode,url,secret FROM responder WHERE id=1").fetchone() or ('dot','','')


class FormError(ValueError):
    """Safe, field-specific message suitable for display."""


class SettingsChanged(FormError):
    def __init__(self):
        super().__init__('Responder settings or assignments changed. Review the current selection before saving.')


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


def switch_unavailable(accounts):
    if not getattr(accounts,'require_context_sync',False):
        return None
    sync = getattr(accounts,'context_sync',None)
    if not sync:
        return 'Enable the shared automation library before switching.'
    if not getattr(sync.service,'managed',None):
        return 'Configure private context readers before switching.'
    return None


def save(accounts, mode, url, secret, *, expected=None):
    url,secret = validate(mode,url,secret)
    with _settings_lock, closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        status = ResponderStatus.read(db)
        status.check_review(expected)
        import context_repository
        if context_repository.controls_locked(db):
            raise SettingsChanged()
        current,stored_url,stored_key,accepted = db.execute(
            'SELECT mode,url,secret,accepted_id FROM responder WHERE id=1').fetchone() or ('dot','','','')
        if current!=mode and (reason := switch_unavailable(accounts)):
            raise FormError(reason)
        if stored_url and url:
            raise FormError('Revoke the saved webhook before replacing it.')
        if mode == 'dot':
            url,secret = stored_url,stored_key
        else:
            url,secret = (url,secret) if url else (stored_url,stored_key)
            if not url:
                raise FormError('Enter the webhook URL and key before activation.')
            if not accepted or (current != 'grok' and not getattr(accounts,'context_sync',None)):
                # Release SQLite before the hosted connectivity check. A pin or
                # another process may change the selection while it is running.
                db.commit()
                accepted = 'ha-'+secrets.token_hex(12)
                try:
                    post_webhook(url,secret,dict(kind='connectivity_check',test_id=accepted))
                except (OSError,HTTPException):
                    raise FormError('Webhook acceptance unconfirmed') from None
                db.execute('BEGIN IMMEDIATE')
                ResponderStatus.read(db).check_review(status.review_stamp)
        if current!=mode and getattr(accounts,'context_sync',None):
            if context_repository.controls_locked(db):
                raise SettingsChanged()
            context_repository.start(db,current,mode,status.assignment_revision)
            if stored_url and status.accepted:
                return
            mode = current
        if current!=mode:
            from assignments import changed
            changed(db)
        db.execute('INSERT OR REPLACE INTO responder(id,mode,url,secret,accepted_id) VALUES(1,?,?,?,?)',
                   (mode,url,secret,accepted))


def revoke(accounts, *, expected=None):
    with _settings_lock, closing(accounts.connect()) as db, db:
        from assignments import RESPONDER
        db.execute('BEGIN IMMEDIATE')
        ResponderStatus.read(db).check_review(expected)
        import context_repository
        if context_repository.controls_locked(db) or ((getattr(accounts,'require_context_sync',False) or getattr(accounts,'context_sync',None)) and ResponderStatus.read(db).mode=='grok'):
            raise FormError('Switch to Dot before revoking the webhook.')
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
        origin = None
        if marker.startswith('DOT-WA-INVOKE '):
            mode = effective_owner(db,RESPONDER,mode)
            if mode == 'grok' and event_ref and generation:
                owner = db.execute('SELECT name FROM accounts WHERE ref=? AND request_key=? '
                                   'AND ref NOT IN (SELECT ref FROM deleting)',(ref,generation)).fetchone()
                if owner:
                    origin = db.execute("SELECT chat FROM invocation_event_refs WHERE ref=? AND account=? AND generation=?",
                                        (event_ref,ref,generation)).fetchone()
        elif marker.startswith('DOT-WA-ACTIVITY'):
            mode = effective_owner(db,'whatsapp-live-events',mode)
    if mode == 'dot':
        return slack()
    payload = {'account_ref':ref,'marker':marker,'kind':'whatsapp_signal'}
    if marker.startswith('DOT-WA-INVOKE '):
        payload = invocation_payload(ref,marker,event_ref,'owner')
        if owner:
            payload['owner_name'] = owner[0]
            if origin:
                payload.update(requester_identity(ref,generation,origin[0],'owner',None,owner[0],event_ref))
    post_webhook(url,secret,payload)
    if event_ref and payload.get('caller_kind') == 'owner':
        return 'grok_accepted'
