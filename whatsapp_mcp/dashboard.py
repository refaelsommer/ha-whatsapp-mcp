"""Supervisor ingress dashboard for the single-app pairing candidate."""
from pathlib import Path
import hmac
import json
import re
import secrets
import subprocess
import time
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode
from contextlib import closing
from http.client import HTTPException
from worker_http import WorkerConnection

from concurrent.futures import ThreadPoolExecutor
from member_directory import MemberDirectory
from action_history import ActionHistoryRepository
from accounts import SLOTS
import member_picker
import booking_review
import invocation_queue
import chat_permissions
import assignments
import responder
import backup_dashboard
import dashboard_views as views


THEME = '<meta name="color-scheme" content="light dark"><style>' + Path(__file__).with_name('dashboard.css').read_text() + '</style>'


def account_health(ref, worker):
    if not worker or worker.process.poll() is not None:
        return 'Worker starting'
    conn = WorkerConnection(ref, timeout=2)
    try:
        conn.request('GET', '/healthz', headers={'Authorization': 'Bearer ' + worker.token})
        with conn.getresponse() as response:
            if response.status == 503:
                return 'Signed out'
            if response.status != 200:
                return 'Health check unavailable'
            state = response.read(32).strip()
            return {b'ok': 'Logged in', b'pairing': 'Awaiting QR scan'}.get(state, 'Unknown session state')
    except (OSError, HTTPException):
        return 'Worker starting'
    finally:
        conn.close()



class Dashboard(ThreadingHTTPServer):
    def recovery_reaction(self, account, generation, chat, event_ref, emoji):
        provider = getattr(self.workers,'member_providers',{}).get(account)
        if not provider:
            return 'disabled'
        with closing(self.accounts.connect()) as db:
            source = db.execute("""SELECT e.message_id FROM invocation_event_refs e JOIN accounts a
                ON a.ref=e.account AND a.request_key=e.generation WHERE e.account=? AND e.generation=?
                AND e.chat=? AND e.ref=? AND NOT EXISTS (SELECT 1 FROM invocation_event_refs newer
                WHERE newer.account=e.account AND newer.generation=e.generation AND newer.chat=e.chat
                AND newer.message_id=e.message_id AND newer.rowid>e.rowid)""",
                (account,generation,chat,event_ref)).fetchone()
        return provider.reaction(chat,source[0],emoji) if source else 'source_unavailable'

    def __init__(self, address, accounts, workers):
        self.catalog = None
        self.accounts = accounts
        self.action_history = ActionHistoryRepository(accounts)
        self.member_directory = MemberDirectory(accounts)
        self.workers = workers
        self.member_wake_bots = frozenset()
        self.member_review_configured = False
        self.form_token = secrets.token_urlsafe(32)
        self.recoverable = invocation_queue.interrupted_dispatches(accounts)
        super().__init__(address, Handler)

    def verify_request(self, request, address):
        return address[0] == '172.30.32.2'


class Handler(BaseHTTPRequestHandler):
    @property
    def params(self):
        return {k:v[0][:160] for k,v in parse_qs(self.path.partition('?')[2]).items()
                if k in ('q','list','tab','view','add','chat')}

    def tr(self, text):
        return views.HE.get(text, text) if views.language(self) == 'he' else text

    def log_message(self, *args):
        pass

    def reply(self, status, data, mime='text/html; charset=utf-8', script_nonce=None):
        if isinstance(data, str) and mime.startswith('text/html') and '<main' in data:
            lang = views.language(self)
            data = data.replace('<html lang="en">', f'<html lang="{lang}" dir="{"rtl" if lang == "he" else "ltr"}">', 1)
            main = data.index('>', data.index('<main')) + 1
            route = self.path.partition('?')[0].lstrip('/')
            if self.params.get('q'):
                def retain_filter(match):
                    url = match.group(1)
                    return 'action="'+url+('&amp;' if '?' in url else '?')+escape(urlencode({'q':self.params['q']}))+'"'
                data = re.sub(r'action="((?:\.\./)?(?:chat-access-revoke(?:-policy)?|named-read-revoke|named-read-stop|revoke-invoker)(?:\?[^"]*)?)"',retain_filter,data)
            controls = views.controls(self.path, self.params, lang)
            if route == '':
                data = data.replace('</header>', controls + '</header>', 1)
            else:
                data = data[:main] + controls + data[main:]
            if status == 200 and self.command == 'GET' and (
                    route in ('', 'settings', 'dot', 'grok', 'queues', 'approvals') or route in {f'setup/{ref}' for ref in SLOTS}):
                script_nonce = script_nonce or secrets.token_urlsafe(16)
                if route in ('','queues','approvals','dot','grok') or route.startswith('setup/'):
                    data = data.replace('</main>', f'<script nonce="{script_nonce}">{views.EVENT_TIMES}</script></main>',1)
                if route == '':
                    data = data.replace('</main>', f'<script nonce="{script_nonce}">{views.APPROVAL_REFRESH}</script></main>',1)
                if 'data-editor' in data or 'data-popup' in data or (route.startswith('setup/') and self.params.get('add') == '1'):
                    data = data.replace('</main>', f'<script nonce="{script_nonce}">{views.MEMBER_DIALOG}</script></main>',1)
                if route == 'queues':
                    data = data.replace('</main>', f'<script nonce="{script_nonce}">{views.QUEUE_REFRESH}</script></main>',1)
                if route == 'settings':
                    data = data.replace('</main>', f'<script nonce="{script_nonce}">{views.RESPONDER_FORM}</script></main>',1)
                refresh = ''
                if route in ('', 'dot', 'grok', 'queues', 'approvals') or route.startswith('setup/'):
                    query = views.urlencode(self.params)
                    refresh_url = './' + route.rsplit('/', 1)[-1] + ('?' + query if query else ('' if route else '?home=1'))
                    label = self.tr("Refresh list")
                    refresh = (f'<a class="refresh-list" href="{escape(refresh_url, quote=True)}" aria-label="{label}" title="{label}">'
                               '<svg aria-hidden="true" focusable="false" width="20" height="20" viewBox="0 0 24 24" '
                               'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
                               '<path d="M20 7v5h-5M20 12a8 8 0 1 0-2.35 5.65"/></svg></a>')
                back = ''
                if route:
                    home = '../' if route.startswith('setup/') else './'
                    back = f'<a class="back-button" href="{home}?home=1">{self.tr("All accounts")}</a>'
                toolbar = f'<div class="page-actions">{back}{refresh}</div>'
                if route == '':
                    data = data.replace('<!--accounts-refresh-->', toolbar, 1)
                else:
                    data = data.replace('</nav>', '</nav>' + toolbar, 1)
                data = data.replace('</main>', views.list_navigation(route, self.params, script_nonce) + '</main>', 1)
        if isinstance(data, str):
            data = data.encode()
        self.send_response(status)
        if 'lang' in parse_qs(self.path.partition('?')[2]):
            base = self.headers.get('X-Ingress-Path', '').rstrip('/')
            if not base.startswith('/') or not all(c.isalnum() or c in '/_-' for c in base):
                base = ''
            self.send_header('Set-Cookie', f'wa_dashboard_lang={views.language(self)}; Path={base}/; Max-Age=31536000; HttpOnly; SameSite=Lax')
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'none'; form-action 'self'; connect-src 'self'; img-src 'self'; style-src 'unsafe-inline'; base-uri 'none'" + (f"; script-src 'nonce-{script_nonce}'" if script_nonce else ""))
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(data)

    def permissions_panel(self, ref, name):
        tr = self.tr
        rows = []
        grants = []
        for target, label, source_key, target_key, role in self.server.accounts.permission_targets(ref):
            choices = {'none':'No access','read_all':'Read · All chats','write':'Write · Approved chats only','write_all':'Write · All chats'}
            if role == 'read':
                choices['read'] = 'Read · Approved chats only'
            if role != 'none':
                grants.append(f'<li><bdi>{escape(label)}</bdi><span class="state">{tr(choices[role])}</span></li>')
            options = ''.join(
                f'<label><input type="radio" name="role" value="{value}"'
                f'{" checked" if role == value else ""}> {tr(title)}</label>'
                for value, title in choices.items())
            rows.append(f'<form method="post" action="../permissions/{ref}/{target}"><fieldset>'
                        f'<legend>{escape(label)}</legend>{options}'
                        f'<input type="hidden" name="source" value="{escape(source_key, quote=True)}">'
                        f'<input type="hidden" name="target" value="{escape(target_key, quote=True)}">'
                        f'<input type="hidden" name="token" value="{self.server.form_token}">'
                        f'<button>{tr("Save")}</button></fieldset></form>')
        summary = ('<ul class="access-list">' + ''.join(grants) + '</ul>' if grants else
                   f'<p>{tr("This account has no access to other WhatsApp accounts.")}</p>')
        action = 'Manage permissions' if grants else 'Add permissions'
        return (f'<section class="panel access-panel"><h2>{tr("Access to other accounts")}</h2>{summary}'
                f'<button popovertarget="permissions">{tr(action)}</button>'
                f'<div popover id="permissions" role="dialog" aria-labelledby="permission-title">'
                f'<h2 id="permission-title">{escape(name)} · {tr("Account permissions")}</h2>'
                f'<p>{tr("Read allows lookup. Write also allows sending and deleting as the selected account.")}</p>'

                + (''.join(rows) or tr("No other accounts.")) +
                f'<button popovertarget="permissions" popovertargetaction="hide">{tr("Close")}</button></div></section>')

    def signal_panel(self, ref, name, kind):
        tr = self.tr
        lists = self.server.signal_lists
        generation = self.server.accounts.generation(ref)
        key = escape(generation, quote=True)
        token = self.server.form_token
        label = {'names':'Invocation name','reactions':'Invocation emoji','chats':'WhatsApp chat ID'}[kind]
        hidden = (f'<input type="hidden" name="token" value="{token}">'
                  f'<input type="hidden" name="generation" value="{key}">')
        with closing(self.server.accounts.connect()) as db:
            rows = lists.values(ref, kind, db)
        items = []
        for idx, (value, alias) in enumerate(rows.items()):
            if not views.matches(self.params.get('q',''),value,alias):
                continue
            val = escape(value, quote=True)
            items.append(f'<li><span dir="auto">{val}<small>{escape(alias)}</small></span>'
                         f'<button popovertarget="del{idx}" class="remove">{tr("Delete")}</button>'
                         f'<div popover id="del{idx}" role="dialog" aria-label="{tr("Confirm deletion")}">'
                         f'<h2>{tr("Delete")} · {tr(label)}?</h2><p><bdi>{val}</bdi> · '
                         f'{escape(name)}?</p>'
                         f'<form method="post" action="../signals/{ref}/{kind}/delete">{hidden}'
                         f'<input type="hidden" name="value" value="{val}"><div class="actions">'
                         f'<button type="button" popovertarget="del{idx}" popovertargetaction="hide" class="open">{tr("Cancel")}</button>'
                         f'<button class="remove">{tr("Confirm delete")}</button></div></form></div></li>')
        return (f'<section class="panel"><div class="listhead"><h2>{tr("Invocation settings")}</h2>'
                f'<button popovertarget="add" aria-label="{tr("Add")} · {tr(label)}">＋</button></div>'
                + views.search({'names':'Search invocation names','reactions':'Search reactions','chats':'Search chat IDs or aliases'}[kind], self.params, tr)
                + f'<ul class="settings-list">{"".join(items)}</ul>'
                + ('' if items else '<p>'+tr('No matches.' if rows else 'No entries yet.')+'</p>')
                + f'<p>{tr("Separate emoji with commas. Changes apply automatically." if kind=="reactions" else "Changes take effect at the next app restart. Chat IDs here configure signal routing.")}</p>'
                f'<div popover id="add" role="dialog" aria-label="{tr("Add")} · {tr(label)}"><h2>{tr("Add")} · {tr(label)}</h2>'
                f'<form method="post" action="../signals/{ref}/{kind}/add">{hidden}'
                f'<label>{tr(label)}<input name="value" required maxlength="128" autocomplete="off"></label>'
                f'<div class="actions"><button type="button" class="open" popovertarget="add" popovertargetaction="hide">{tr("Cancel")}</button>'
                f'<button>{tr("Add")}</button></div></form></div></section>')

    def delete_page(self, ref, stage, mode, ticket):
        tr = self.tr
        name = dict(self.server.accounts.list()).get(ref)
        if name is None:
            return self.reply(404, 'Unknown account')
        button = 'Continue to final confirmation' if stage == 'review' else 'Permanently delete account'
        title = 'Delete account?' if stage == 'review' else 'Final confirmation'
        return self.reply(200, f'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{tr(title)}</title>
{THEME}<main class="detail"><div class="panel danger"><a class="back-button" href="../setup/{ref}">{tr("Cancel and return to account")}</a><h1>{tr(title)}</h1>
<p><strong>{escape(name)}</strong> · {tr("Deletion permanently removes the linked session, archived messages, reactions and temporary files from this app and frees its slot. This cannot be undone. Pairing again starts a new local archive.")}</p>
<p>{tr("Chats on your phone, delivered files and existing backups remain. Review the device under Linked devices in WhatsApp.")}</p>
<form method="post"><input type="hidden" name="stage" value="{stage}"><input type="hidden"
name="mode" value="{mode}"><input type="hidden" name="ticket" value="{ticket}">
<button>{tr(button)}</button></form></div></main></html>''')

    def delete_ticket(self, ref, generation, stage, mode, expires):
        data = repr((ref, generation, stage, mode, expires)).encode()
        return str(expires) + '.' + hmac.digest(self.server.form_token.encode(), data, 'sha256').hex()

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        tr = self.tr
        path = self.path.partition('?')[0]
        if path == '/member-invocation-status':
            query = parse_qs(self.path.partition('?')[2])
            ref, grant = query.get('account',[''])[0], query.get('grant',[''])[0]
            message=query.get('message_id',[''])[0]
            if ref not in SLOTS or not grant:
                return self.reply(400, 'Account and grant required', 'text/plain')
            with closing(self.server.accounts.connect()) as db:
                row = db.execute("""SELECT i.kind,i.source_time,i.state,i.expires<=unixepoch(),
                    i.next_wake>0,i.receipt IS NOT NULL,i.ref
                    FROM invocation_participants p JOIN accounts a ON a.request_key=p.generation
                    LEFT JOIN member_invocations i ON i.grant_id=p.id AND i.generation=p.generation
                      AND i.chat=p.chat AND i.participant=p.participant AND (?='' OR i.message=?)
                    WHERE a.ref=? AND p.id=? ORDER BY julianday(i.source_time) DESC,i.rowid DESC LIMIT 1""",
                    (message,message,ref,grant)).fetchone()
            if not row:
                return self.reply(404, 'Unknown member grant', 'text/plain')
            result = {'latest': None}
            if row[0] is not None:
                result['latest'] = dict(trigger=row[0],source_time=row[1],state=row[2],
                    expired=bool(row[3]),wake_selected=bool(row[4]),has_receipt=bool(row[5]))
                if message:
                    result['latest']['event_ref']=row[6]
            return self.reply(200, json.dumps(result), 'application/json')
        if path == '/cloud-tools':
            if self.server.catalog is None:
                return self.reply(503, 'Shared cloud disabled', 'text/plain')
            try:
                names = sorted(tool['name'] for tool in self.server.catalog.list_tools())
            except (HTTPException, OSError, RuntimeError, ValueError, KeyError):
                return self.reply(503, 'Shared catalog unavailable', 'text/plain')
            return self.reply(200, json.dumps({'tools': names}), 'application/json')
        if path.startswith('/backup-delete/'):
            return backup_dashboard.deletion(self,path.removeprefix('/backup-delete/'),None,THEME,'grok' if parse_qs(self.path.partition('?')[2]).get('origin')==['grok'] else 'dot')
        if path == '/icon.png':
            return self.reply(200, Path(__file__).with_name('icon.png').read_bytes(), 'image/png')
        if path == '/approval-bell':
            return self.reply(200,chat_permissions.queue_and_bell(self.server,tr))
        if path == '/approvals':
            body = chat_permissions.panel(self.server,tr,query=self.params.get('q',''),pending_only=True)
            return self.reply(200,f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                              f'<title>{tr("Pending chat approvals")}</title>{THEME}<main class="chat-permissions"><h1>{tr("Pending chat approvals")}</h1>{body}</main></html>')
        if path in ('/queues','/queue-list'):
            rows = []
            for responder_key, account, chat, waiting, total, seq in invocation_queue.active_queues(self.server.accounts):
                button = ''
                if waiting:
                    button = f"""<button popovertarget="queue-{seq}">{tr("Empty queue")}</button>
                    <div popover id="queue-{seq}" role="dialog" aria-labelledby="confirm-{seq}">
                    <h2 id="confirm-{seq}">{tr("Empty queue")} · <bdi>{escape(chat)}</bdi>?</h2>
                    <p>{escape(account)} · {tr("Waiting")}: {waiting}</p>
                    <form class="actions" action="empty-queue" method="post">
                    <input type="hidden" name="token" value="{self.server.form_token}">
                    <input type="hidden" name="through" value="{seq}">
                    <button class="open" type="button" popovertarget="queue-{seq}" popovertargetaction="hide">{tr("Cancel")}</button>
                    <button>{tr("Empty queue")}</button></form></div>"""
                target = invocation_queue.resend_target(self.server.accounts,seq) if waiting else None
                if target:
                    source_seq, event_ref, version = target
                    button = f"""<button popovertarget="resend-{seq}">{tr("Resend trigger")}</button>
                        <div popover id="resend-{seq}" role="dialog" aria-labelledby="resend-title-{seq}">
                        <h2 id="resend-title-{seq}">{tr("Resend trigger")} · <bdi>{escape(chat)}</bdi>?</h2>
                        <p>{tr("Notify the assigned responder again for the oldest waiting request in this chat?")}</p>
                        <form class="actions" action="resend-trigger" method="post">
                        <input type="hidden" name="token" value="{self.server.form_token}">
                        <input type="hidden" name="seq" value="{source_seq}">
                        <input type="hidden" name="event_ref" value="{escape(event_ref,quote=True)}">
                        <input type="hidden" name="version" value="{version}">
                        <button class="open" type="button" popovertarget="resend-{seq}" popovertargetaction="hide">{tr("Cancel")}</button>
                        <button>{tr("Resend trigger")}</button></form></div>""" + button
                button += f"""<button class="danger" popovertarget="reset-{seq}">{tr("Reset queue")}</button>
                    <div popover id="reset-{seq}" role="dialog" aria-labelledby="reset-title-{seq}">
                    <h2 id="reset-title-{seq}">{tr("Reset queue")} · <bdi>{escape(chat)}</bdi>?</h2>
                    <p>{tr("Discard waiting requests and close outstanding invocations in this chat? This cannot be undone.")}</p>
                    <form class="actions" action="reset-queue" method="post">
                    <input type="hidden" name="token" value="{self.server.form_token}">
                    <input type="hidden" name="through" value="{seq}">
                    <button class="open" type="button" popovertarget="reset-{seq}" popovertargetaction="hide">{tr("Cancel")}</button>
                    <button class="danger">{tr("Reset queue")}</button></form></div>"""
                rows.append(f'<li><div><strong><bdi>{escape(chat)}</bdi></strong><p>{escape(account)} · {escape(responder_key)}</p>'
                            f'<p>{tr("Waiting")}: {waiting} · {tr("Started or awaiting reconciliation")}: {total-waiting}</p></div>{button}</li>')
            body = '<ul class="settings-list">' + ''.join(rows) + '</ul>' if rows else f'<p>{tr("No active queues.")}</p>'
            body += booking_review.panel(self.server,tr,queue_only=True)[1]
            section = f'<section class="queue-list">{body}</section>'
            if path == '/queue-list':
                return self.reply(200,section)
            return self.reply(200, f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                              f'<title>{tr("Queues")}</title>{THEME}<main class="account-detail queue-page"><h1>{tr("Queues")}</h1>{section}</main></html>')
        if path == '/settings':
            return self.reply(200, f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                f'<title>{tr("Settings")} · WhatsApp MCP</title>{THEME}<main class="chat-permissions">'
                f'<h1>{tr("Settings")}</h1>{responder.panel(self.server,tr).replace("<details ", "<details open ",1) if "responder=open" in self.path else responder.panel(self.server,tr)}{assignments.panel(self.server,tr).replace("<details ", "<details open ",1) if "assignments=open" in self.path else assignments.panel(self.server,tr)}</main></html>')
        if path in ('/dot','/grok'):
            grok = path == '/grok'
            name = 'GrokBot' if grok else 'Dot'
            origin = path[1:]
            tab = self.params.get('tab','history')
            tabs = {'history':'Action history','backups':'Automation backups','invokers':'Authorized Users','reads':'Chat permissions'}
            if tab not in tabs:
                tab = 'history'
            navigation = views.segmented_links(
                (f'?tab={key}', tr(label), key == tab) for key, label in tabs.items()
            )
            if tab == 'reads':
                from chat_permissions import panel as shared_panel
                body = shared_panel(self.server,tr,self.params.get("view"),"?tab=reads&amp;",self.params.get("q",""))
            elif tab == 'invokers':
                body = views.invocation_people(self.server,self.params,tr)
            elif tab == 'history':
                body = views.history(self.server,self.params,tr)
            else:
                body = backup_dashboard.panel(self.server,self.params,tr,origin)
            if tab in ('reads','invokers'):
                suffix = urlencode({'origin':origin,'view':self.params.get('view','pending')})
                body = re.sub(r'action="((?:chat-access-|named-read-)[a-z-]+|confirm-invoker|decline-invoker|revoke-invoker|member-rules)"',
                              rf'action="\1?{escape(suffix)}"',body)
            mode,url,_ = responder.settings(self.server.accounts)
            metrics = [('Default responder','GrokBot' if mode=='grok' else 'Dot')]
            if grok:
                metrics.extend([('Webhook','Configured' if url else 'Not configured'),
                                ('Hosted responder connector','Configured' if getattr(self.server,'grok_runtime_configured',False) else 'Not configured')])
            else:
                metrics.extend([('Shared tunnel',self.server.tunnel.status() if self.server.tunnel else 'Disabled'),
                                ('Shared plugin','Configured' if self.server.catalog else 'Disabled')])
            metrics.append(('Automation library','Configured' if getattr(self.server,'library',None) else 'Disabled'))
            connection = '<dl class="metrics responder-metrics">'+''.join(f'<div><dt>{tr(label)}</dt><dd>{tr(value)}</dd></div>'
                                                   for label,value in metrics)+'</dl>'
            return self.reply(200, f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                              f'<title>{name} · WhatsApp MCP</title>{THEME}<main class="dot-dashboard"><h1>{name}</h1>'
                              f'{connection}<nav class="segments">{navigation}</nav>{body}</main></html>')
        if path == '/':
            accounts = self.server.accounts.list()
            with ThreadPoolExecutor(max_workers=10) as pool:
                statuses = dict(zip((ref for ref, _ in accounts),
                                    pool.map(account_health, (ref for ref, _ in accounts),
                                             (self.server.workers.running.get(ref) for ref, _ in accounts))))
            rows = []
            for ref, name in accounts:
                state = statuses[ref]
                if not views.matches(self.params.get('q',''),ref,name,state,tr(state)):
                    continue
                style = 'state online' if state == 'Logged in' else 'state'
                rows.append(f'<article class="account"><div><strong>{escape(name)}</strong>'
                            f'<span class="ref">{ref}</span></div><span class="{style}">{tr(state)}</span>'
                            f'<a class="open" href="setup/{ref}" aria-label="View account: {escape(name, quote=True)}">{tr("View account")}</a></article>')
            form = ''
            used = {ref for ref, _ in accounts}
            available = SLOTS[2:] if self.server.accounts.reserve_legacy else SLOTS
            if any(ref not in used for ref in available):
                form = f'''<section class="panel"><h2>{tr("Add account")}</h2><form class="add" method="post" action="accounts" autocomplete="off"><label>{tr("Display label")}
<textarea name="display_label" rows="1" cols="24" maxlength="64" required autocomplete="off" placeholder="{tr("e.g. Personal")}"></textarea></label><input type="hidden" name="token" value="{self.server.form_token}">
<input type="hidden" name="request" value="{secrets.token_hex(16)}"><button>＋ {tr("Add account")}</button></form></section>'''
            return self.reply(200, f'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{tr("WhatsApp accounts")}</title>
{THEME}<main><header class="accounts-heading"><img src="icon.png" alt="" width="52" height="52"><h1>{tr("WhatsApp accounts")}</h1></header><nav class="dashboard-toolbar" aria-label="{tr("Dashboard navigation")}"><a class="open" href="dot">Dot</a><a class="open" href="grok">GrokBot</a>{chat_permissions.queue_and_bell(self.server,tr)}</nav>
<dl class="metrics"><div><dt>{tr("Dashboard")}</dt><dd>{tr("Running")}</dd></div><div><dt>{tr("Shared tunnel")}</dt><dd>{tr(self.server.tunnel.status() if self.server.tunnel else "Disabled")}</dd></div><div><dt>{tr("Account slots")}</dt><dd>{len(accounts)} / {len(SLOTS)}</dd></div></dl>
<section class="panel"><h2>{tr("Accounts")}</h2><!--accounts-refresh-->{views.search('Search accounts',self.params,tr)}{''.join(rows) or '<p>'+tr('No matches.' if accounts else 'No accounts added yet.')+'</p>'}</section>{form}</main></html>''')
        if path.startswith('/delete/'):
            ref = path.removeprefix('/delete/')
            generation = self.server.accounts.generation(ref)
            if generation is None or not self.server.workers.removable(ref):
                return self.reply(404, 'Account unavailable for removal')
            # QR status can follow a logout while the slot still holds an archive.
            # Both confirmation pages explicitly authorize full local removal.
            mode = 'full'
            ticket = self.delete_ticket(ref, generation, 'review', mode, int(time.time()) + 600)
            return self.delete_page(ref, 'review', mode, ticket)
        if path.startswith('/setup/'):
            ref = path.removeprefix('/setup/')
            name = dict(self.server.accounts.list()).get(ref)
            if ref not in SLOTS or name is None:
                return self.reply(404, 'Unknown account')
            state = account_health(ref, self.server.workers.running.get(ref))
            refresh = '<meta http-equiv="refresh" content="5">'
            if state == 'Logged in':
                refresh = ''
                content = f'<p>{tr("This account is linked.")}</p>'
            elif state == 'Awaiting QR scan':
                content = (f'<p>{tr("On your phone, open WhatsApp → Linked devices → Link a device.")}</p>'
                           f'<img class="qr" src="../pair/{ref}" alt="WhatsApp pairing QR code">')
            elif state == 'Signed out':
                content = f'<p>{tr("WhatsApp has ended the pairing session.")}</p>'
            else:
                content = f'<p>{tr("Waiting for WhatsApp. This page checks again automatically.")}</p>'
            if state == 'Logged in':
                content += self.permissions_panel(ref, name)
            lists = getattr(self.server, 'signal_lists', None)
            choices = {'names':'Invocation Names','reactions':'Invocation reactions','chats':'Verified WhatsApp chat IDs'} if lists and ref in lists.base else {}
            choices['permissions'] = 'Chat permissions'
            choices['users'] = 'Authorized Users'
            selected = self.params.get('list')
            if selected not in choices:
                selected = next(iter(choices))
            tabs = ''.join(f'<a aria-current="{str(k == selected).lower()}" href="?list={k}">{tr(v)}</a>' for k,v in choices.items())
            content += f'<nav class="segments account-tabs" aria-label="{tr("Settings")}">{tabs}</nav>'
            if selected == 'users':
                pending = self.params.get('view','pending') != 'approved'
                nav = ''.join(f'<a aria-current="{str(active).lower()}" href="?list=users&amp;view={view}">{tr(title)}</a>'
                              for view,title,active in [('pending','Pending',pending),('approved','Approved',not pending)])
                cards = views.authorized_rows(self.server,tr,ref,pending)
                with closing(self.server.accounts.connect()) as db:
                    from assignments import RESPONDER, effective_owner
                    default, = db.execute('SELECT mode FROM responder WHERE id=1').fetchone() or ('dot',)
                    owner = effective_owner(db,RESPONDER,default)
                status = ''
                if owner not in self.server.member_wake_bots:
                    notice = tr('Member replies are awaiting a dedicated responder connection.')
                    status = f'<p class="note" role="status">{notice} <bdi>{"GrokBot" if owner=="grok" else "Dot"}</bdi></p>'
                elif not self.server.member_review_configured:
                    status = f'<p class="note" role="status">{tr("Free-text member replies are awaiting policy review setup.")}</p>'
                content += f'<section class="panel"><h2>{tr("Authorized Users")}</h2>{status}{member_picker.picker(self.server,ref,self.params,tr)}<nav class="segments">{nav}</nav>'+(''.join(cards) or f'<p>{tr("No matches.")}</p>')+'</section>'
            elif selected == 'permissions':
                content += chat_permissions.account_controls(self.server,ref,tr)
                content += chat_permissions.panel(self.server,tr,self.params.get('view'),'?list=permissions&amp;',self.params.get('q',''),account_ref=ref)
            else:
                content += self.signal_panel(ref,name,selected)
            if self.server.workers.removable(ref):
                content += (f'<section class="panel danger"><h2>{tr("Danger zone")}</h2><a href="../delete/{ref}">{tr("Delete account")}</a>'
                            f'<p>{tr("Permanently remove this account and its local data from this app.")}</p></section>')
            return self.reply(200, f'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">{refresh}
<title>{escape(name)} · WhatsApp accounts</title>{THEME}<main class="account-detail">
<h1>{escape(name)}</h1><p class="ref">{ref} · {tr(state)}</p>{content}</main></html>''')
        prefix = '/pair/'
        ref = path[len(prefix):] if path.startswith(prefix) else None
        if ref not in SLOTS or ref not in dict(self.server.accounts.list()):
            return self.reply(404, 'Unknown account')
        worker = self.server.workers.running.get(ref)
        if not worker or worker.process.poll() is not None:
            return self.reply(503, 'Worker starting. Refresh in a moment.')
        conn = WorkerConnection(ref, timeout=3)
        try:
            conn.request('GET', '/pair', headers={'Authorization': 'Bearer ' + worker.token})
            with conn.getresponse() as response:
                if response.status != 200:
                    return self.reply(503, 'Pairing QR unavailable. Return to accounts or refresh.')
                payload = response.read(512 * 1024 + 1)
                if response.headers.get_content_type() != 'image/png' or len(payload) > 512 * 1024:
                    return self.reply(502, 'Unexpected pairing response')
                return self.reply(200, payload, 'image/png')
        except (OSError, HTTPException):
            return self.reply(503, 'Pairing service starting. Refresh in a moment.')
        finally:
            conn.close()

    def do_POST(self):
        from_inbox = self.path in {f'/{action}?inbox=1' for action in (
            'confirm-invoker','decline-invoker','chat-access-approve-all','chat-access-approve','chat-access-decline','named-read-decline','named-read-approve-chat','named-read-approve','named-read-standing','named-read-revoke')}
        path, _, query = self.path.partition('?')
        account_ref = parse_qs(query).get('account',[''])[0]
        view = parse_qs(query).get('view',['pending'])[0]
        account_return = None
        if account_ref in SLOTS and view in ('pending','approved') and path.startswith(('/chat-access-','/named-read-')):
            account_return = f'setup/{account_ref}?list=permissions&view={view}'
            self.path = path
        if account_ref in SLOTS and path in ('/confirm-invoker','/decline-invoker','/revoke-invoker') and view in ('pending','approved'):
            account_return = f'setup/{account_ref}?list=users&view={view}'
            self.path = path
        origin = parse_qs(query).get('origin',[''])[0]
        if origin in ('dot','grok'):
            if path.startswith(('/chat-access-','/named-read-')):
                account_return = origin+'?tab=reads&'+urlencode({'view':view if view in ('approved','pending') else 'pending'})
                self.path = path
            elif path in ('/member-rules','/confirm-invoker','/decline-invoker','/revoke-invoker'):
                account_return = origin+'?tab=invokers'
                self.path = path
            elif path.startswith('/backup-delete/'):
                self.path = path
        if account_return and parse_qs(query).get('q'):
            account_return += '&'+urlencode({'q':parse_qs(query)['q'][0]})
        if from_inbox:
            self.path = self.path.partition('?')[0]
        deleting = self.path.startswith('/delete/')
        approving = self.path.startswith('/approve/')
        signals = self.path.startswith('/signals/')
        backup = self.path.startswith("/backup-delete/")
        permissions = self.path.startswith('/permissions/')
        if not permissions and not backup and self.path not in ('/resend-trigger','/close-booking','/reset-queue','/close-uncertain-invocation','/member-defaults','/member-rules','/add-invoker','/automation-assignment','/empty-queue','/account-chat-access','/responder-revoke','/responder','/accounts','/decline-invoker','/revoke-invoker','/confirm-invoker','/named-read-decline','/named-read-approve-chat','/named-read-approve','/named-read-revoke','/named-read-standing','/named-read-stop','/chat-access-approve-all','/chat-access-approve','/chat-access-decline','/chat-access-revoke','/chat-access-reopen','/chat-access-reconsider','/chat-access-upgrade','/chat-access-revoke-policy') and not deleting and not approving and not signals:
            return self.reply(404, 'Unknown operation')
        try:
            size = int(self.headers.get('Content-Length', '0'))
            policy_form = self.path in ('/member-defaults','/member-rules','/confirm-invoker','/add-invoker')
            limit = 500000 if policy_form else 32768 if self.path in ('/add-invoker','/responder','/responder-revoke') else 2048
            if not 0 < size <= limit or self.headers.get_content_type() != 'application/x-www-form-urlencoded':
                return self.reply(400, 'Invalid account form')
            form = parse_qs(self.rfile.read(size).decode(), strict_parsing=True, keep_blank_values=policy_form, max_num_fields=8 if policy_form else 4)
            if self.path == '/close-booking':
                if (set(form)!={'lane','action','stamp','token'} or any(len(v)!=1 for v in form.values())
                        or not hmac.compare_digest(form['token'][0].encode(),self.server.form_token.encode())):
                    return self.reply(403,'Invalid booking form')
                try:
                    booking_review.close_booking(self.server.accounts,form['lane'][0],form['action'][0],form['stamp'][0])
                except ValueError:
                    return self.reply(409,self.tr("Booking changed. Refresh before continuing."))
                self.send_response(303)
                self.send_header('Location','queues')
                self.end_headers()
                return
            if self.path == '/close-uncertain-invocation':
                if (set(form)!={'account','event_ref','message','token'} or any(len(v)!=1 for v in form.values())
                        or not hmac.compare_digest(form['token'][0],self.server.form_token)):
                    return self.reply(403,'Invalid recovery request')
                result=invocation_queue.close_uncertain(self.server.accounts,form['account'][0],form['event_ref'][0],form['message'][0],self.server.recoverable,self.server.recovery_reaction)
                return self.reply(200,json.dumps(result),'application/json')
            from member_policy import decode
            if self.path == '/member-defaults':
                if set(form)!={'account','generation','default_revision','rules','token'} or any(len(v)!=1 for v in form.values()) or not hmac.compare_digest(form['token'][0],self.server.form_token):
                    return self.reply(403,'Invalid defaults request')
                ref=form['account'][0]
                self.server.accounts.save_defaults(ref,form['generation'][0],int(form['default_revision'][0]),decode(form))
                self.send_response(303)
                self.send_header('Location',f'setup/{ref}?list=users&view=approved')
                self.end_headers()
                return
            if self.path == '/member-rules':
                if (set(form) != {'account','grant','revision','rules','token','topics','topic_revision'} or any(len(v)!=1 for v in form.values())
                        or not hmac.compare_digest(form['token'][0],self.server.form_token)):
                    return self.reply(403,'Invalid rules request')
                ref = form['account'][0]
                self.server.accounts.save_member_rules(ref,form['grant'][0],int(form['revision'][0]),
                                                      decode(form),
                                                      (form['topics'][0],int(form['topic_revision'][0])))
                self.send_response(303)
                self.send_header('Location',account_return or f'setup/{ref}?list=users&view=approved')
                self.end_headers()
                return
            if self.path == '/add-invoker':
                if (set(form) != {'ref','generation','chat','person','revision','token','topics','rules'} or
                        any(len(v)!=1 for v in form.values()) or not hmac.compare_digest(form['token'][0],self.server.form_token)):
                    return self.reply(403,'Invalid approval')
                ref,gen,chat,person = (form[k][0] for k in ('ref','generation','chat','person'))
                if ref not in SLOTS or gen != self.server.accounts.generation(ref):
                    return self.reply(409,'Account changed')
                label,members = member_picker.roster(self.server,ref,chat)
                if person not in members:
                    return self.reply(409,'Member unavailable')
                rules = decode(form)
                self.server.accounts.approve_member(ref,gen,chat,person,label,members[person],
                                                    form['topics'][0],int(form['revision'][0]),rules)
                self.send_response(303)
                self.send_header('Location',f'setup/{ref}?list=users&view=approved')
                self.end_headers()
                return
            if self.path == '/resend-trigger':
                if (set(form) != {'token','seq','event_ref','version'} or any(len(v)!=1 for v in form.values())
                        or not hmac.compare_digest(form['token'][0].encode(),self.server.form_token.encode())
                        or any(not re.fullmatch(r'[0-9]{1,18}',form[k][0]) for k in ('seq','version'))):
                    return self.reply(403,'Invalid queue form')
                if not invocation_queue.resend_trigger(self.server.accounts,int(form['seq'][0]),
                        form['event_ref'][0],int(form['version'][0])):
                    return self.reply(409,self.tr('This request changed. Refresh the queue.'))
                self.send_response(303)
                self.send_header('Location','queues')
                self.end_headers()
                return
            if self.path in ('/empty-queue','/reset-queue'):
                if (set(form) != {'token','through'} or any(len(v)!=1 for v in form.values())
                        or not hmac.compare_digest(form['token'][0].encode(),self.server.form_token.encode())
                        or not form['through'][0].isascii() or not form['through'][0].isdigit()
                        or len(form['through'][0])>18):
                    return self.reply(403,'Invalid queue form')
                if self.path == '/reset-queue':
                    try:
                        invocation_queue.reset_queue(self.server.accounts,int(form['through'][0]),self.server.recoverable,self.server.recovery_reaction)
                    except ValueError as error:
                        return self.reply(409,self.tr('Dispatch in progress. Refresh and try again.') if str(error)=='Dispatch in progress' else self.tr('Queue needs reconciliation.'))
                else:
                    invocation_queue.empty_queue(self.server.accounts, int(form['through'][0]))
                self.send_response(303)
                self.send_header('Location','queues')
                self.end_headers()
                return
            if self.path == '/account-chat-access':
                if (set(form) != {'token','ref','generation','role'} or any(len(v)!=1 for v in form.values())
                        or not hmac.compare_digest(form['token'][0],self.server.form_token)):
                    return self.reply(403,'Invalid permission change')
                ref = form['ref'][0]
                chat_permissions.set_account_role(self.server.accounts,ref,form['generation'][0],form['role'][0])
                self.send_response(303)
                self.send_header('Location',f'setup/{ref}?list=permissions')
                self.end_headers()
                return
            if self.path == '/automation-assignment':
                if (set(form)!={'key','selection','revision','token'} or any(len(v)!=1 for v in form.values())
                        or not hmac.compare_digest(form['token'][0].encode(),self.server.form_token.encode())):
                    return self.reply(403,'Invalid assignment form')
                try:
                    assignments.select(self.server.accounts,form['key'][0],form['selection'][0],form['revision'][0])
                except ValueError as error:
                    return self.reply(409,escape(str(error)))
                self.send_response(303)
                self.send_header('Location','settings?assignments=open#assignments')
                self.end_headers()
                return
            if self.path in ('/responder','/responder-revoke'):
                if (form.keys() - ({'token','confirm'} if self.path=='/responder-revoke' else {'mode','url','secret','token'}) or any(len(v)!=1 for v in form.values())
                        or not hmac.compare_digest(form.get('token',[''])[0].encode(),self.server.form_token.encode())):
                    return self.reply(403,'Invalid settings form')
                try:
                    if self.path == '/responder-revoke':
                        if set(form) != {'token','confirm'} or form['confirm'] != ['yes']:
                            return self.reply(403,'Confirmation required')
                        responder.revoke(self.server.accounts)
                    else:
                        responder.save(self.server.accounts,form.get('mode',[''])[0],form.get('url',[''])[0],form.get('secret',[''])[0])
                    if self.headers.get('X-Responder-Panel') == '1':
                        return self.reply(200,responder.panel(self.server,self.tr))
                except responder.FormError as error:
                    editor = responder.panel(self.server,self.tr,error,form.get('mode',['grok'])[0])
                    if self.headers.get('X-Responder-Panel') == '1':
                        return self.reply(400,editor)
                    return self.reply(400,f'<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{self.tr("Settings")}</title>{THEME}<main><a class="back-button" href="settings">{self.tr("Settings")}</a>{editor}</main></html>')
                self.send_response(303)
                self.send_header('Location','settings?responder=open#responder-settings')
                self.end_headers()
                return
            if self.path.startswith('/chat-access-'):
                from chat_permissions import decide
                if (set(form) != {'token','grant'} or any(len(v)!=1 for v in form.values())
                        or not hmac.compare_digest(form['token'][0].encode(),self.server.form_token.encode())):
                    return self.reply(403,'Invalid permission request')
                try:
                    if self.path == '/chat-access-approve-all':
                        chat_permissions.approve_all_for_request(self.server.accounts,form['grant'][0])
                    elif self.path == '/chat-access-revoke-policy':
                        from legacy_permissions import revoke
                        revoke(self.server,form['grant'][0])
                    else:
                        decide(self.server.accounts,form['grant'][0],self.path.removeprefix('/chat-access-'))
                except ValueError:
                    return self.reply(409,'Request unavailable')
                self.send_response(303)
                self.send_header('Location','./?home=1' if from_inbox else account_return or 'dot?tab=reads')
                self.end_headers()
                return
            if self.path in ('/named-read-decline','/named-read-approve-chat','/named-read-approve','/named-read-revoke','/named-read-standing','/named-read-stop'):
                import read_requests
                if (set(form) != {'token','grant'} or any(len(v)!=1 for v in form.values())
                        or not hmac.compare_digest(form['token'][0].encode(),self.server.form_token.encode())):
                    return self.reply(403,'Invalid approval request')
                try:
                    read_requests.decide(self.server.accounts,form['grant'][0],
                        {'decline':'decline','chat':'approve_chat','approve':'approved','revoke':'revoked','standing':'standing','stop':'stop'}[self.path.split('-')[-1]])
                except ValueError:
                    return self.reply(409,'Request unavailable')
                self.send_response(303)
                self.send_header('Location','./?home=1' if from_inbox else account_return or 'dot?tab=reads')
                self.end_headers()
                return
            if self.path in ('/decline-invoker','/revoke-invoker','/confirm-invoker'):
                with_policy = self.path == '/confirm-invoker' and set(form) == {'token','grant','topics','revision','rules'}
                if ((not with_policy and set(form) != {'token','grant'}) or any(len(v) != 1 for v in form.values())
                        or not hmac.compare_digest(form['token'][0].encode(), self.server.form_token.encode())):
                    return self.reply(403, 'Invalid revocation request')
                if self.path == '/confirm-invoker':
                    try:
                        policy = (form['topics'][0],int(form['revision'][0]),
                                  decode(form)) if with_policy else None
                        member_picker.confirm_request(self.server,form['grant'][0],policy)
                    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):
                        return self.reply(409, 'Check the current member, request and rules before approving.')
                elif self.path == '/decline-invoker':
                    with closing(self.server.accounts.connect()) as db, db:
                        db.execute('DELETE FROM invocation_permission_requests WHERE id=?',(form['grant'][0],))
                else:
                    self.server.accounts.revoke_participant(form['grant'][0])
                self.send_response(303)
                self.send_header('Location', './?home=1' if from_inbox else account_return or 'dot?tab=invokers')
                self.end_headers()
                return
            if permissions:
                parts = self.path.split('/')
                if (len(parts) != 4 or parts[2] not in SLOTS or parts[3] not in SLOTS
                        or set(form) != {'source','target','role','token'} or any(len(v)!=1 for v in form.values())
                        or not hmac.compare_digest(form['token'][0].encode(), self.server.form_token.encode())):
                    return self.reply(403, 'Invalid permission request')
                try:
                    self.server.accounts.set_permission(parts[2], parts[3], form['source'][0],
                                                        form['target'][0], form['role'][0])
                except ValueError:
                    return self.reply(409, 'Account or role changed. Reload the dashboard.')
                self.send_response(303)
                self.send_header('Location', '../../setup/' + parts[2])
                self.end_headers()
                return
            if backup:
                return backup_dashboard.deletion(self,self.path.removeprefix('/backup-delete/'),form,THEME,'grok' if origin=='grok' else 'dot')
            if signals:
                parts = self.path.strip('/').split('/')
                if (len(parts) != 4 or parts[2] not in ('names', 'reactions', 'chats') or parts[3] not in ('add', 'delete')
                        or set(form) != {'value', 'generation', 'token'} or any(len(v) != 1 for v in form.values())
                        or not hmac.compare_digest(form['token'][0].encode(), self.server.form_token.encode())):
                    return self.reply(403, 'Invalid list request.')
                _, ref, kind, action = parts
                try:
                    self.server.signal_lists.edit(ref, form['generation'][0], kind, form['value'][0], action == 'add')
                except ValueError as error:
                    return self.reply(400, escape(str(error)))
                self.send_response(303)
                self.send_header('Location', f'../../../setup/{ref}?list={kind}')
                self.end_headers()
                return
            if approving:
                ref = self.path.removeprefix('/approve/')
                if (ref not in getattr(self.server, 'approval_routes', set())
                        or set(form) != {'token', 'generation', 'alias', 'jid'}
                        or any(len(values) != 1 for values in form.values())
                        or not hmac.compare_digest(form['token'][0].encode(), self.server.form_token.encode())):
                    return self.reply(403, 'Invalid approval request')
                try:
                    receipt = self.server.workers.approvals.issue(ref, form['generation'][0],
                        form['alias'][0].strip(), form['jid'][0].strip())
                except (ValueError, OSError):
                    return self.reply(400, 'The alias and chat ID must match this registered account.')
                return self.reply(200, f'<meta name="viewport" content="width=device-width,initial-scale=1">{THEME}'
                    f'<main class="detail"><section class="panel"><h1>Approval reference</h1><p>Give this reference privately to Dot.</p><code>{escape(receipt)}</code>'
                    f'<p><a class="back-button" href="../setup/{ref}">Return to account</a></p></section></main>')
            if deleting:
                ref = self.path.removeprefix('/delete/')
                stage, mode, ticket = (form[key][0] for key in ('stage', 'mode', 'ticket'))
                generation = self.server.accounts.generation(ref)
                expires = int(ticket.partition('.')[0])
                if (generation is None or not self.server.workers.removable(ref)
                        or stage not in ('review', 'confirm') or mode != 'full'
                        or expires < time.time()
                        or not hmac.compare_digest(ticket.encode(), self.delete_ticket(
                            ref, generation, stage, mode, expires).encode())):
                    return self.reply(403, 'Confirmation expired. Return to the account and try again.')
                if stage == 'review':
                    return self.delete_page(ref, 'confirm', mode,
                        self.delete_ticket(ref, generation, 'confirm', mode, expires))
                try:
                    self.server.workers.remove(ref, generation, False)
                except (OSError, ValueError, subprocess.TimeoutExpired):
                    return self.reply(409, 'Deletion could not be confirmed. Return to the dashboard to check the account.')
                self.send_response(303)
                self.send_header('Location', '../')
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                return
            if not hmac.compare_digest(form['token'][0].encode(), self.server.form_token.encode()):
                return self.reply(403, 'Reload the dashboard and try again')
            label = form['display_label'][0] if 'display_label' in form else form['name'][0]
            ref = self.server.accounts.add(' '.join(label.splitlines()), form['request'][0])
        except (KeyError, ValueError):
            return self.reply(400, 'Unable to add account. Reload and check available slots.')
        self.send_response(303)
        self.send_header('Location', 'setup/' + ref)
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
