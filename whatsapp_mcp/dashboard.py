"""Supervisor ingress dashboard for the single-app pairing candidate."""
from pathlib import Path
import hmac
import json
import secrets
import sqlite3
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode
from contextlib import closing
from http.client import HTTPException
from worker_sessions import WorkerSessions

from backup_repository import BackupRepository
from member_directory import MemberDirectory
from member_roster import MemberRoster
from action_history import ActionHistoryRepository
from accounts import SLOTS
from dashboard_controls import page_heading
from dashboard_forms import authenticated_fields, read_form
import account_admin
import account_overview
import account_detail
import dashboard_members
import booking_review
import queue_views
import invocation_queue
import chat_permission_views
import assignments
import responder_settings_views
import backup_dashboard
import dashboard_confirmations as confirmations
import dashboard_language
from translation import translate
import dashboard_layout
import dashboard_permissions
import dashboard_queues
import dashboard_responder


SIMPLE_ACTIONS = dashboard_queues.PATHS | {
    '/invite-revoke',
    '/context-backup', '/context-interval', '/context-cancel', '/automation-assignment', '/account-chat-access', '/responder-revoke', '/responder', '/accounts',
}

THEME = '<meta name="color-scheme" content="light dark"><style>' + Path(__file__).with_name('dashboard.css').read_text() + '</style>'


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

    def __init__(self, address, accounts, workers, *, worker_sessions=None, member_roster=None):
        self.worker_sessions = worker_sessions if worker_sessions is not None else WorkerSessions(workers)
        self.catalog = None
        self.accounts = accounts
        self.backups = BackupRepository(accounts)
        self.action_history = ActionHistoryRepository(accounts)
        self.member_directory = MemberDirectory(accounts)
        self.member_roster = member_roster if member_roster is not None else MemberRoster(workers.storage)
        self.workers = workers
        self.member_wake_bots = frozenset()
        self.member_review_configured = False
        self.form_token = secrets.token_urlsafe(32)
        self.recoverable = invocation_queue.interrupted_dispatches(accounts)
        super().__init__(address, Handler)

    def verify_request(self, request, address):
        return address[0] == '172.30.32.2'


class Handler(BaseHTTPRequestHandler):
    def parse_request(self):
        if not super().parse_request():
            return False
        self.language = dashboard_language.language(self)
        return True

    @property
    def params(self):
        return {k:v[0][:160] for k,v in parse_qs(self.path.partition('?')[2]).items()
                if k in ('q','list','tab','view','add','chat')}

    def tr(self, key, **params):
        return translate(key, self.language, **params)

    def log_message(self, *args):
        pass

    def reply(self, status, data, mime='text/html; charset=utf-8', script_nonce=None, *, interactive=True):
        if isinstance(data, str) and mime.startswith('text/html') and '<main' in data:
            data, script_nonce = dashboard_layout.render(
                data, self.path, self.params, self.language, self.tr,
                interactive=interactive and status == 200 and self.command == 'GET', script_nonce=script_nonce)
        if isinstance(data, str):
            data = data.encode()
        self.send_response(status)
        if 'lang' in parse_qs(self.path.partition('?')[2]):
            self.send_header('Set-Cookie', dashboard_language.preference_cookie(self.headers, self.language))
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'none'; form-action 'self'; connect-src 'self'; img-src 'self'; style-src 'unsafe-inline'; base-uri 'none'" + (f"; script-src 'nonce-{script_nonce}'" if script_nonce else ""))
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(data)

    def delete_page(self, ref, name, stage, ticket):
        tr = self.tr
        review = stage == 'review'
        title = tr('dashboard.delete_account_question' if review else 'dashboard.final_confirmation')
        details = [
            tr('dashboard.account.delete_warning'),
            tr('dashboard.account.deletion_preserves'),
        ]
        return self.reply(200, confirmations.page(THEME, title, name, details, f'../setup/{ref}',
            tr('dashboard.cancel_and_return_to_account'), f'../delete/{ref}', dict(stage=stage, mode='full', ticket=ticket),
            tr('dashboard.continue_to_final_confirmation' if review else 'dashboard.permanently_delete_account')))

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        tr = self.tr
        path = self.path.partition('?')[0]
        if path == '/owner-pair-preview':
            pairing = getattr(getattr(self.server.workers,'approvals',None),'pairing',None)
            key = parse_qs(self.path.partition('?')[2]).get('ref',[])
            if pairing and len(key)==1 and key[0].isascii():
                image = pairing.admin_preview(key[0])
                if image:
                    return self.reply(200,image,'image/png')
            return self.reply(404,'Unavailable','text/plain')
        if path == '/member-invocation-status':
            query = parse_qs(self.path.partition('?')[2], keep_blank_values=True)
            if any(len(query.get(key, [])) != 1 for key in ('account', 'grant')):
                return self.reply(400, 'Account and grant required', 'text/plain')
            ref, grant = query['account'][0], query['grant'][0]
            if ref not in SLOTS or not grant:
                return self.reply(400, 'Account and grant required', 'text/plain')
            ids = query.get('message_id', [])
            if len(ids) > 1 or ids == ['']:
                return self.reply(400, 'Provide a single message ID', 'text/plain')
            result = self.server.member_directory.invocation_status(ref, grant, ids[0] if ids else None)
            if result is None:
                return self.reply(404, 'Unknown member grant', 'text/plain')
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
            return self.reply(200,chat_permission_views.queue_and_bell(self.server,tr))
        if path == '/approvals':
            body = chat_permission_views.panel(self.server,tr,query=self.params.get('q',''),pending_only=True)
            title = tr("dashboard.pending_chat_approvals")
            return self.reply(200, dashboard_layout.document(title, THEME, page_heading(title) + body, 'chat-permissions'))
        if path in ('/queues','/queue-list'):
            body = queue_views.queue_list(invocation_queue.queue_cards(self.server.accounts), self.server.form_token, tr)
            body += booking_review.panel(self.server,tr,queue_only=True)[1]
            section = f'<section class="queue-list">{body}</section>'
            if path == '/queue-list':
                return self.reply(200,section)
            title = tr("dashboard.queues")
            return self.reply(200, dashboard_layout.document(title, THEME, page_heading(title) + section, 'account-detail queue-page'))
        if path == '/context-self-audit':
            from context_audit import self_audit
            try:
                result = self_audit(self.server.accounts,self.path.partition('?')[2])
            except (ValueError, OSError, sqlite3.Error):
                return self.reply(400,'Unavailable','text/plain')
            return self.reply(200,json.dumps(result),'application/json')
        if path == '/context-status':
            import context_repository
            from sync_view_model import SyncViewModel
            with closing(self.server.accounts.connect()) as db:
                if self.headers.get('X-Sync-Stamp')==SyncViewModel(context_repository.dashboard_state(db)).dashboard_stamp(self.server.form_token):
                    return self.reply(204,'')
            return self.reply(200,responder_settings_views.panels(self.server,tr,responder_only=True))
        if path == '/settings':
            query = parse_qs(self.path.partition('?')[2])
            expanded = {name for name in ('responder', 'assignments') if query.get(name) == ['open']}
            panels = responder_settings_views.panels(self.server, tr, expanded=expanded)
            invitations = getattr(getattr(self.server,'catalog',None),'invitations',None)
            if invitations:
                from invitation_views import panel
                panels += panel(invitations,self.server.form_token,tr)
            title = tr("dashboard.settings")
            return self.reply(200, dashboard_layout.document(f'{title} · WhatsApp MCP', THEME, page_heading(title) + panels, 'chat-permissions'))
        if path in ('/dot', '/grok'):
            return self.reply(200, dashboard_responder.overview(self.server, path[1:], self.params, tr, THEME))
        if path == '/' and self.path in ('/', '/?preview=en', '/?preview=he'):
            pairing = getattr(getattr(self.server.workers,'approvals',None),'pairing',None)
            preview = pairing.admin_preview(page=True) if pairing and pairing.preview else None
            if preview:
                key, default = preview
                self.language = self.path.partition('=')[2] or default
                from dashboard_controls import segmented_links
                choices = segmented_links([(f'?preview={lang}',translate('language.native_name',lang),self.language==lang)
                                           for lang in ('en','he')])
                title = tr('dashboard.link_your_additional_phone')
                content = (f'<nav class="languages segments" aria-label="{tr("dashboard.language")}">{choices}</nav>'
                           f'<section class="panel"><h1>{title}</h1>'
                           f'<p>{tr("dashboard.pairing.scan_warning")}</p>'
                           f'<img class="qr" src="owner-pair-preview?ref={key}" alt="{tr("dashboard.whatsapp_pairing_qr_code")}">'
                           f'<a class="back-button" href="./?home=1">{tr("dashboard.all_accounts")}</a></section>')
                return self.reply(200,dashboard_layout.document(title,THEME,content,'account-detail'),interactive=False)
        if path == '/':
            overview = account_overview.AccountOverview.load(
                self.server.accounts, self.server.worker_sessions, self.params.get('q', ''), tr)
            tunnel = self.server.tunnel
            return self.reply(200, account_overview.page(
                overview, self.params, tr, THEME, self.server.form_token,
                tunnel.status() if tunnel else 'dashboard.disabled', chat_permission_views.queue_and_bell(self.server, tr)))
        if path.startswith('/delete/'):
            ref = path.removeprefix('/delete/')
            identity = self.server.accounts.dashboard_identity(ref)
            if identity is None or not self.server.workers.removable(ref):
                return self.reply(404, self.tr('dashboard.account_unavailable_for_removal'))
            # QR status can follow a logout while the slot still holds an archive.
            # Both confirmation pages explicitly authorize full local removal.
            name, generation = identity
            deadline = confirmations.deadline_after(confirmations.ACCOUNT_DELETE_SECONDS)
            ticket = confirmations.sign(self.server.form_token, ref, generation, 'review', 'full', deadline)
            return self.delete_page(ref, name, 'review', ticket)
        if path.startswith('/setup/'):
            ref = path.removeprefix('/setup/')
            model = account_detail.AccountDetail.load(self.server.accounts, self.server.worker_sessions,
                getattr(self.server, 'signal_lists', None), ref, self.params.get('list'))
            if model is None:
                return self.reply(404, self.tr('dashboard.unknown_account'))
            page = account_detail.page(self.server, model, self.params, tr, THEME)
            if page is None or self.server.accounts.dashboard_identity(ref) != (model.name, model.generation):
                return self.reply(409, self.tr('dashboard.account_changed'))
            return self.reply(200, page)
        prefix = '/pair/'
        ref = path[len(prefix):] if path.startswith(prefix) else None
        identity = self.server.accounts.dashboard_identity(ref) if ref in SLOTS else None
        if identity is None:
            return self.reply(404, self.tr('dashboard.unknown_account'))
        expected = parse_qs(self.path.partition('?')[2], keep_blank_values=True).get('generation')
        if expected is not None and expected != [identity[1]]:
            return self.reply(409, self.tr('dashboard.account_changed'))
        result = self.server.worker_sessions.pairing_qr(ref)
        if self.server.accounts.dashboard_identity(ref) != identity:
            return self.reply(409, self.tr('dashboard.account_changed'))
        return self.reply(result.status, result.body, result.content_type)

    def valid_form(self, form, *fields):
        return authenticated_fields(form, self.server.form_token, *fields)

    def valid_form_token(self, value):
        return hmac.compare_digest(value.encode(), self.server.form_token.encode())

    def redirect(self, location, *, no_store=False):
        self.send_response(303)
        self.send_header('Location', location)
        if no_store:
            self.send_header('Cache-Control', 'no-store')
        self.end_headers()

    def do_POST(self):
        from_inbox = self.path in {f'/{action}?inbox=1' for action in (
            'confirm-invoker','decline-invoker','chat-access-approve-all','chat-access-approve','chat-access-decline','named-read-decline','named-read-approve-chat','named-read-approve','named-read-standing','named-read-revoke')}
        path, _, query = self.path.partition('?')
        query = parse_qs(query)
        account_ref = query.get('account',[''])[0]
        view = query.get('view',['pending'])[0]
        account_return = None
        if (path == '/account-chat-access' or path.startswith('/permissions/')) and view in ('pending','approved'):
            self.path = path
        if account_ref in SLOTS and view in ('pending','approved') and path.startswith(('/chat-access-','/named-read-')):
            account_return = f'setup/{account_ref}?list=permissions&view={view}'
            self.path = path
        if account_ref in SLOTS and path in dashboard_members.DECISIONS and view in ('pending','approved'):
            account_return = f'setup/{account_ref}?list=users&view={view}'
            self.path = path
        origin = query.get('origin',[''])[0]
        if origin in ('dot','grok'):
            if path.startswith(('/chat-access-','/named-read-')):
                account_return = origin+'?tab=reads&'+urlencode({'view':view if view in ('approved','pending') else 'pending'})
                self.path = path
            elif path in ('/member-rules','/confirm-invoker','/decline-invoker','/revoke-invoker'):
                account_return = origin+'?tab=invokers'
                self.path = path
            elif path.startswith('/backup-delete/'):
                self.path = path
        if account_return and query.get('q'):
            account_return += '&'+urlencode({'q':query['q'][0]})
        if from_inbox:
            self.path = self.path.partition('?')[0]
        deleting = self.path.startswith('/delete/')
        approving = self.path.startswith('/approve/')
        signals = self.path.startswith('/signals/')
        backup = self.path.startswith("/backup-delete/")
        permissions = self.path.startswith('/permissions/')
        if (self.path not in SIMPLE_ACTIONS and self.path not in dashboard_permissions.DECISION_PATHS
                and self.path not in dashboard_members.PATHS
                and not any((permissions, backup, deleting, approving, signals))):
            return self.reply(404, self.tr('dashboard.unknown_operation'))
        try:
            form = read_form(self.path, self.headers, self.rfile)
        except ValueError:
            return self.reply(400, self.tr('dashboard.invalid_account_form'))
        try:
            if self.path == '/invite-revoke':
                invitations = getattr(getattr(self.server,'catalog',None),'invitations',None)
                if not invitations or not self.valid_form(form,'invitation'):
                    return self.reply(403,self.tr('dashboard.invalid_account_form'))
                invitations.revoke(form['invitation'][0])
                return self.redirect('./settings#invitations',no_store=True)
            if self.path in dashboard_queues.PATHS:
                return dashboard_queues.update(self, form)
            if self.path in dashboard_members.PATHS:
                return dashboard_members.update(self, form, './?home=1' if from_inbox else account_return)
            if self.path == '/account-chat-access':
                return dashboard_permissions.update_account_role(self, form, query)
            if self.path == '/context-backup':
                return dashboard_responder.request_backup(self,form)
            if self.path == '/context-interval':
                return dashboard_responder.save_interval(self,form)
            if self.path == '/context-cancel':
                if not self.valid_form(form,'token','switch_id'):
                    return self.reply(403,self.tr('dashboard.invalid_form'))
                import context_repository
                try:
                    context_repository.cancel(self.server.accounts,form['switch_id'][0])
                except ValueError:
                    return self.reply(409,self.tr('dashboard.switch_changed'))
                return self.redirect('settings?responder=open#responder-settings')
            if self.path == '/automation-assignment':
                if not self.valid_form(form, 'key', 'selection', 'revision'):
                    return self.reply(403,self.tr('dashboard.invalid_assignment_form'))
                try:
                    assignments.select(self.server.accounts,form['key'][0],form['selection'][0],form['revision'][0])
                except ValueError as error:
                    return self.reply(409,escape(self.tr(str(error))))
                return self.redirect('settings?assignments=open#assignments')
            if self.path in ('/responder','/responder-revoke'):
                return dashboard_responder.update(self, form, THEME)
            if self.path in dashboard_permissions.DECISION_PATHS:
                if not self.valid_form(form, 'grant'):
                    return self.reply(403, self.tr('dashboard.invalid_permission_request'))
                try:
                    dashboard_permissions.apply_decision(self.server, self.path, form['grant'][0])
                except ValueError:
                    return self.reply(409, self.tr('dashboard.request_unavailable'))
                return self.redirect('./?home=1' if from_inbox else account_return or 'dot?tab=reads')
            if permissions:
                return dashboard_permissions.update_delegation(self, form, query)
            if backup:
                return backup_dashboard.deletion(self,self.path.removeprefix('/backup-delete/'),form,THEME,'grok' if origin=='grok' else 'dot')
            if signals:
                return account_admin.edit_signals(self, form)
            if approving:
                return account_admin.issue_approval(self, form, THEME)
            if deleting:
                return account_admin.delete(self, form)
            if self.path == '/accounts':
                return account_admin.create(self, form)
        except (KeyError, ValueError):
            return self.reply(400, self.tr('dashboard.invalid_dashboard_operation'))
        except sqlite3.OperationalError:
            return self.reply(503, self.tr('dashboard.database.unavailable'))
        return self.reply(404, self.tr('dashboard.unknown_operation'))
