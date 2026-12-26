"""Owner-only enrollment with automatic or fixed SELF provisioning. Only the requesting owner's SELF receives the QR."""
from contextlib import closing
import base64
import logging
import re
import secrets
import shutil
import sqlite3
from threading import Lock
import time

from accounts import MAX_ACCOUNT_NAME_CHARS, account_is_current
from archive_client import paired_identity, paired_label
import owner_phone_policy
from automation_library import MAX_AUTOMATIONS
from automation_schema import tool
from invocation_provider import InvocationProvider
from member_roster import PERSON, GROUP, ROSTER_TRANSPORT_ERRORS
from runtime_config import PROCESS_SHUTDOWN_SECONDS, POLICY_REFRESH_SECONDS
from translation import translate
from worker_sessions import WorkerSessions
from workers import Workers

DEFAULT_NAMES = ('העוזר האישי שלי', 'Botfather')
PAIR_SECONDS = 90
QR_START_SECONDS = 8
QR_POLL_SECONDS = .5
NAME = 'pair_owner_phone'


def schema(common, *, automatic=False):
    purpose = ('Add a WhatsApp account to MCP by QR (הוספת חשבון וואטסאפ, להוסיף חשבון, שלח QR לסריקה). '
               'Also handles link/connect WhatsApp, scan a pairing code, add my number, or test adding another account '
               '(חבר את הוואטסאפ שלי, הוסף מספר, קישור מכשיר, שלח פה קוד לסריקה). '
               'Use the intent in any language. The requester must own the phone. HA identifies it after scanning. '
               'Questions about availability alone do not initiate pairing. '
               if automatic else 'Link the preconfigured additional WhatsApp account owned by the requester by QR. ')
    return tool(NAME, purpose +
                'Only on a fresh explicit owner text request in an approved chat. Begin once. '
                'HA delivers the QR exclusively to the verified self-chat of the invoking account. '
                'Other chats receive only a receipt-based notice. Never send an admin link or choose a recipient. '
                'Never forward QR images. Poll status with the same invocation '
                'until ready or expired. Finish with the returned introduction only on ready. Never retry an uncertain send.',
                {**common, 'operation': {'type':'string','enum':['begin','status','cancel']}})


class PairingExpired(Exception):
    pass


class OwnerPairing:
    def __init__(self, services, config, routes, library):
        self.library = library
        self.accounts = services.accounts
        self.live = services.workers
        self.sessions = services.worker_sessions
        self.services = services
        self.routes = routes
        # Accept the legacy setting during upgrades, but never use it for delivery.
        if isinstance(config,dict) and 'dashboard_url' in config:
            config = config.copy()
            owner_phone_policy.dashboard_url(config.pop('dashboard_url'))
        self.include_enrolled = False
        if isinstance(config,dict) and 'include_enrolled' in config:
            config = config.copy()
            self.include_enrolled = config.pop('include_enrolled')
            if type(self.include_enrolled) is not bool or set(config) not in ({'source'}, {'sources'}):
                raise ValueError('Automatic enrollment required')
        self.templates = {}
        self.automatic = isinstance(config,dict) and set(config) in ({'source'},{'sources'})
        self.pending_origin = None
        self.managed = {}
        self.activation = None
        self.retry_activation_at = 0
        self.next_dashboard_check = 0
        if self.automatic:
            sources = config.get('sources',[config.get('source')])
            required = {'invocation_start','invocation_finish','send_media'}
            native = {r['ref'] for r in routes if 'url' not in r and required <= set(r['tools'])}
            if (not isinstance(sources,list) or not sources or
                    not all(isinstance(ref,str) and ref in native for ref in sources)
                    or len(set(sources))!=len(sources)):
                raise ValueError('Distinct native owner routes required')
            self.dashboard_template = sources[0]
            self.sources = frozenset(sources)
            self.native_sources = self.sources
            self.target = self.expected = None
        else:
            self._fixed(services, config, routes)
            self.sources = frozenset([self.source])
        if library is None:
            raise ValueError('Pairing needs the automation library')
        self.activated = bool(self.target and self.accounts.generation(self.target))
        self.lock = Lock()
        self.pending = None
        self.deadline = 0
        # A pending worker has no cloud profile, grants, publisher or account row.
        self.stage = Workers(self.accounts, self.live.storage.parent / 'pending-owner', self.live.binary)
        self.stage.storage.chmod(0o711)
        if self.target:
            self._paths(self.target)
        self.reader = WorkerSessions(self.stage)
        with closing(self.accounts.connect()) as db, db:
            if self.target and not self.activated and db.execute('SELECT 1 FROM dot_automations WHERE key=?',(self.key,)).fetchone():
                raise ValueError('Pairing key already in use')
            db.execute('CREATE TABLE IF NOT EXISTS owner_pairing_jobs '
                       '(action TEXT PRIMARY KEY, target TEXT, generation TEXT, state TEXT)')
            if 'language' not in {row[1] for row in db.execute('PRAGMA table_info(owner_pairing_jobs)')}:
                db.execute("ALTER TABLE owner_pairing_jobs ADD COLUMN language TEXT DEFAULT 'he'")
            if self.activated and not db.execute("SELECT 1 FROM owner_pairing_jobs WHERE target=? AND generation=? AND state='linked'",
                    (self.target,self.accounts.generation(self.target))).fetchone():
                raise ValueError('Target belongs to an existing account')
            db.execute("UPDATE owner_pairing_jobs SET state='expired' WHERE state IN ('starting','waiting')")
            db.execute('CREATE TABLE IF NOT EXISTS owner_auto_phones '
                       '(target TEXT PRIMARY KEY, generation TEXT, source TEXT, source_generation TEXT, jid TEXT)')
            if self.automatic:
                for ref,generation,jid,source,source_generation in db.execute(
                        'SELECT target,generation,jid,source,source_generation FROM owner_auto_phones'):
                    if source not in self.native_sources or not account_is_current(db,source,source_generation):
                        continue
                    if account_is_current(db,ref,generation):
                        if ref in services.profiles or any(r['ref']==ref for r in routes):
                            raise ValueError('Conflicting owner phone configuration')
                        if not (self.live.storage/ref).is_dir() or paired_identity(self.live.storage,ref) != jid:
                            # Never reconstruct cloud authority for a missing or replaced device.
                            continue
                        self._install(ref, jid, self._profile(source,ref,jid,generation), source, source_generation)
        if self.target:
            self._discard()
        elif self.automatic:
            for ref in self.accounts.allocatable_slots:
                directory = self.stage.storage / ref
                if directory.exists():
                    shutil.rmtree(directory)

    def _fixed(self, services, config, routes):
        if (not isinstance(config,dict) or set(config) != {'source','target','display_name','phone_digits'}
                or not all(isinstance(v,str) for v in config.values())):
            raise ValueError('Invalid owner pairing configuration')
        self.source, self.target = config['source'], config['target']
        self.label = config['display_name'].strip()
        native = {r['ref']: set(r['tools']) for r in routes if 'url' not in r}
        if (self.source == self.target or self.target not in self.accounts.allocatable_slots
                or not 1 <= len(self.label) <= MAX_ACCOUNT_NAME_CHARS or not self.label.isprintable()
                or not {'invocation_start','invocation_finish','send_media'} <= native.get(self.source,set())
                or not {'invocation_start','invocation_finish'} <= native.get(self.target,set())):
            raise ValueError('Invalid pairing routes')
        profile = services.profiles[self.target]
        self.expected = config['phone_digits'] + '@s.whatsapp.net'
        if (not re.fullmatch(r'[1-9][0-9]{6,14}@s\.whatsapp\.net', self.expected)
                or set(profile['invocation_routes']) != {self.expected}
                or set(profile['send_recipients']) != {self.expected}
                or profile['signal'].get('watches')):
            raise ValueError('Pairing requires a dedicated SELF policy')
        self.key = 'owner-phone-' + self.target
        if profile['invocation_routes'][self.expected]['automation'] != self.key:
            raise ValueError('Dedicated owner phone responder required')
        if not self.accounts.generation(self.target):
            profile['signal']['invocation_names'] = ','.join(DEFAULT_NAMES)
            services.signal_lists.base[self.target]['invocation_names'] = ','.join(DEFAULT_NAMES)
        if self.accounts.generation(self.target) is None and (
                services.workers.storage / self.target).exists():
            raise ValueError('Use a clean, unused pairing slot')
        self.accounts.reserved_pairing_slot = self.target

    def _paths(self, ref):
        self.target = ref
        self.key = 'owner-phone-' + ref
        self.staged = self.stage.storage / ref
        self.destination = self.live.storage / ref

    def _profile(self, source, ref, jid, generation):
        return owner_phone_policy.build(self.services.profiles[source],ref,jid,DEFAULT_NAMES,generation,
                                        pairing=self.include_enrolled)

    def _install(self, ref, jid, profile, template, template_generation):
        lists = self.services.signal_lists
        lists.base[ref] = profile['signal']
        profile['signal'] = lists.signal(ref)
        self.services.profiles[ref] = profile
        self.routes.append(owner_phone_policy.route(ref, pairing=self.include_enrolled))
        if self.include_enrolled:
            self.templates[ref] = (template, template_generation)
            self.sources = self.sources | {ref}
        self.library.routes = self.library.routes | {ref}
        self.live.bound_routes.add(ref)
        self.managed[ref] = jid

    def reconcile(self, catalog, lifecycle):
        """Register only a committed generation. Keep unrelated accounts serving on a transient failure."""
        if not self.lock.acquire(blocking=False):
            return
        try:
            now = time.monotonic()
            if self.pending and now >= self.deadline:
                self._end('expired')
            if (self.include_enrolled and not self.pending and not self.activation
                    and now >= self.next_dashboard_check):
                self.next_dashboard_check = now + POLICY_REFRESH_SECONDS
                self._enroll_dashboard()
            if not self.activation or now < self.retry_activation_at:
                return
            ref, generation, profile = self.activation
            if self.accounts.generation(ref) != generation or ref in self.accounts.deleting():
                self.activation = None
                if self.automatic:
                    self.accounts.reserved_pairing_slot = None
                    self.target = None
                return
            if paired_identity(self.live.storage,ref) != self.expected:
                raise ValueError('Paired identity unavailable')
            profiles = self.services.profiles
            lists = self.services.signal_lists
            if self.automatic and ref not in self.managed:
                with closing(self.accounts.connect()) as db:
                    template, template_generation = db.execute(
                        'SELECT source,source_generation FROM owner_auto_phones WHERE target=? AND generation=?',
                        (ref,generation)).fetchone()
                if self.accounts.generation(template) != template_generation or template in self.accounts.deleting():
                    raise ValueError('Pairing template changed')
                self._install(ref, self.expected, profile, template, template_generation)
            route = next((r for r in self.routes if r['ref'] == ref), None)
            if route is None:
                raise ValueError('Missing paired account route')
            profiles[ref]['signal'] = lists.signal(ref)
            from scoped_endpoint import configured_catalog
            handlers = {}
            rebuilt = configured_catalog([route], profiles, self.live.approvals, self.library,
                                         lists, handlers, self.live)
            if rebuilt.local_generations.get(ref) != generation or ref not in handlers:
                raise ValueError('Missing paired account binding')
            history = getattr(getattr(catalog,'context_sync',None),'service',None)
            if history and (history.all_linked or history.auto_include_linked):
                history.scopes.register(ref,generation,self.expected,self_only=True)
            # Readers can be iterating the existing endpoint directory during discovery.
            catalog.endpoints = {**catalog.endpoints, ref: rebuilt.endpoints[ref]}
            catalog.routes.update(rebuilt.routes)
            catalog.invocation_providers.update(rebuilt.invocation_providers)
            catalog.local_generations[ref] = generation
            self.live.source_handlers.update(handlers)
            if self.automatic:
                from invocation_outbox import consume
                lifecycle.monitor(consume, self.accounts, catalog, ref, profiles[ref]['token'], lifecycle.stop)
                self.accounts.reserved_pairing_slot = None
            self.activated = True
            self.activation = None
        except (ValueError, sqlite3.Error, *ROSTER_TRANSPORT_ERRORS):
            self.retry_activation_at = time.monotonic() + POLICY_REFRESH_SECONDS
            logging.warning('Owner phone worker activation deferred')
        finally:
            self.lock.release()

    def _allocate(self, db):
        used = {r['ref'] for r in self.routes} | set(self.services.profiles)
        used.update(row[0] for row in db.execute('SELECT ref FROM accounts'))
        labels = {s['label'] for s in self.services.signal_lists.base.values()}
        for ref in self.accounts.allocatable_slots:
            if ref in used or ref in self.live.running or ref.upper() in labels:
                continue
            if (self.live.storage / ref).exists() or (self.live.storage.parent/'account-config'/ref).exists():
                continue
            if db.execute('SELECT 1 FROM dot_automations WHERE key=?',('owner-phone-'+ref,)).fetchone():
                continue
            self._paths(ref)
            self.accounts.reserved_pairing_slot = ref
            self.expected = None
            self.activated = False
            return
        raise ValueError('No empty pairing slot')

    def _discard(self):
        self.pending_origin = None
        self.stage._stop_account(self.target, PROCESS_SHUTDOWN_SECONDS)
        if self.staged.exists():
            shutil.rmtree(self.staged)
        self.pending = None
        if self.automatic:
            self.accounts.reserved_pairing_slot = None
            self.target = None

    def _end(self, state):
        with closing(self.accounts.connect()) as db, db:
            db.execute('UPDATE owner_pairing_jobs SET state=? WHERE action=?', (state,self.pending))
        self._discard()
        return dict(state=state)

    def expire(self):
        if not self.lock.acquire(blocking=False):
            return
        try:
            if self.pending and time.monotonic() >= self.deadline:
                self._end('expired')
        finally:
            self.lock.release()

    def close(self):
        with self.lock:
            if self.pending:
                self._end('expired')

    def _current_qr(self):
        result = self.reader.pairing_qr(self.target)
        if (result.status == 200 and isinstance(result.body, bytes)
                and result.body.startswith(b'\x89PNG\r\n\x1a\n')):
            return result.body
        return None

    def run(self, endpoint, generation, chat, action, operation, authorize, *, message_id=None, language="he"):
        source = endpoint.ref
        if source not in self.sources:
            raise ValueError('Wrong source account')
        owner = paired_identity(self.live.storage, source)
        if source in self.managed and (owner != self.managed[source] or chat != owner):
            raise ValueError('Paired owner SELF required')
        # Descendants use the original native template so restarts never
        # depend on account order or on a sibling worker's credentials.
        template, template_generation = self.templates.get(source, (source, generation))
        if self.accounts.generation(template) != template_generation or template in self.accounts.deleting():
            raise ValueError('Pairing template changed')
        if not owner or (chat != owner and (not message_id or
                not (PERSON.fullmatch(chat) or GROUP.fullmatch(chat)))):
            raise ValueError('Approved owner and origin required')
        with self.lock:
            authorize()
            if self.pending and time.monotonic() >= self.deadline:
                self._end('expired')
            with closing(self.accounts.connect()) as db:
                row = db.execute('SELECT generation,state,target,language FROM owner_pairing_jobs WHERE action=?',
                                 (action,)).fetchone()
            origin = (source,generation,owner,chat,message_id)
            if action == self.pending and origin != self.pending_origin:
                raise ValueError('Pairing origin changed')
            if row and not self.automatic and row[2] != self.target:
                raise ValueError('Different pairing target')
            if row and row[1] == 'linked':
                return self._ready(row[0], row[2], private=chat == owner,language=row[3])
            if row and action != self.pending:
                return dict(state=row[1])
            if operation == 'begin' and not row:
                if self.pending:
                    raise ValueError('Pairing in progress')
                if self.automatic:
                    if self.target and not self.activated and self.accounts.generation(self.target):
                        raise ValueError('Activation in progress')
                    owner_phone_policy.grant_windows(self.services.profiles[source], active=True)
                else:
                    for ref,_ in self.accounts.list():
                        if (self.live.storage / ref).is_dir() and paired_identity(self.live.storage,ref) == self.expected:
                            raise ValueError('Phone already linked')
                try:
                    with closing(self.accounts.connect()) as db, db:
                        db.execute('BEGIN IMMEDIATE')
                        if not account_is_current(db,source,generation):
                            raise ValueError('Pairing source changed')
                        if self.automatic:
                            self._allocate(db)
                        elif (db.execute('SELECT 1 FROM accounts WHERE ref=?',(self.target,)).fetchone()
                              or self.destination.exists() or self.expected == owner or self.target in self.live.running):
                            raise ValueError('No empty pairing slot')
                        db.execute("INSERT INTO owner_pairing_jobs(action,target,generation,state,language) VALUES(?,?,?,'starting',?)",
                                   (action,self.target,secrets.token_hex(24),language))
                except Exception:
                    if self.automatic:
                        self.accounts.reserved_pairing_slot = None
                        self.target = None
                    raise
                self.pending_origin = origin
                self.pending = action
                self.deadline = time.monotonic() + PAIR_SECONDS
                try:
                    return self._send(endpoint, chat, authorize, owner, message_id, language)
                except Exception:
                    return self._end('unconfirmed')
            if not row:
                raise ValueError('No pairing for this invocation')
            if operation == 'cancel':
                return self._end('cancelled')
            if self.reader.health(self.target) != 'Logged in':
                return dict(state='waiting')
            if self.automatic:
                jid = paired_identity(self.stage.storage,self.target)
                if not re.fullmatch(r'[1-9][0-9]{6,14}@s\.whatsapp\.net',jid or '') or jid == owner:
                    return self._end('identity_mismatch')
                if any((self.live.storage/ref).is_dir() and paired_identity(self.live.storage,ref)==jid
                       for ref,_ in self.accounts.list()):
                    return self._end('already_linked')
                self.expected = jid
                self.label = paired_label(self.stage.storage,self.target) or 'WhatsApp • ' + jid.split('@')[0][-4:]
            self.stage._stop_account(self.target, PROCESS_SHUTDOWN_SECONDS)
            # Check the final persisted identity after the staging writer exits.
            if paired_identity(self.stage.storage,self.target) != self.expected:
                return self._end('identity_mismatch')
            try:
                authorize()
            except Exception:
                self._end('cancelled')
                raise
            if time.monotonic() >= self.deadline:
                return self._end('expired')
            try:
                prepared = None
                if self.automatic:
                    owner_phone_policy.grant_windows(self.services.profiles[source],active=True)
                    prepared = self._profile(template,self.target,self.expected,row[0])
                    self.library.routes = self.library.routes | {self.target}
                self._promote(action, source, generation, row[0])
            except PairingExpired:
                if self.automatic:
                    self.library.routes = self.library.routes - {self.target}
                return self._end('expired')
            except Exception:
                if not self.accounts.generation(self.target) and self.destination.exists() and not self.staged.exists():
                    self.destination.rename(self.staged)
                if self.automatic:
                    self.library.routes = self.library.routes - {self.target}
                self._end('unconfirmed')
                raise
            self.activation = (self.target, row[0], prepared)
            self.pending_origin = None
            self.pending = None
            return dict(state='linked')

    def _send(self, endpoint, chat, authorize, owner, message_id, language):
        self.stage.running[self.target] = self.stage._start(self.target)
        until = time.monotonic() + QR_START_SECONDS
        while time.monotonic() < until:
            qr = self._current_qr()
            if qr:
                break
            time.sleep(QR_POLL_SECONDS)
        else:
            return self._end('unavailable')
        authorize()
        provider = InvocationProvider(endpoint)
        if chat != owner:
            provider.verify_send_scope(chat, message_id)
        caption = translate('pairing.qr_caption', language)
        authorize()
        if time.monotonic() >= self.deadline:
            return self._end('expired')
        source,generation = self.pending_origin[:2]
        if (endpoint.ref != source or self.accounts.generation(source)!=generation
                or paired_identity(self.live.storage,source)!=owner):
            return self._end('identity_mismatch')
        if time.monotonic() >= self.deadline:
            return self._end('expired')
        result = endpoint.call_tool('send_media',dict(recipient=owner,kind='image',mime_type='image/png',path='',source_url='',
                                    data=base64.b64encode(qr).decode('ascii'),caption=caption))
        if result.get('isError'):
            return self._end('unconfirmed')
        InvocationProvider._receipt(owner,result.get('structuredContent') or {})
        if chat != owner:
            try:
                authorize()
                provider.send(chat, translate('pairing.sent_self', language), message_id)
            except Exception:
                # The QR was accepted. A missing notice must never trigger another QR.
                return self._waiting(notice='unconfirmed')
        return self._waiting()

    def _waiting(self, **details):
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE owner_pairing_jobs SET state='waiting' WHERE action=?", (self.pending,))
        return dict(state='waiting', **details, expires_in_seconds=max(0,int(self.deadline-time.monotonic())))

    def _save_responder(self, db, ref, generation):
        # A new generation cannot inherit an existing automation's immutable bindings.
        definition = dict(schema_version=1, name='Owner phone ' + ref,
            instructions='Use the current assigned personal responder for verified owner SELF only. '
                         'Never delegate or broaden scope. Require a receipt for delivery.',
            accounts=[ref], routes=[dict(account_ref=ref)], triggers=[],
            dependencies=[], extensions={}, intended_enabled=True)
        self.library.save(db,'owner-phone-' + ref,dict(revision=0,definition=definition),None,
                          {ref:generation})

    def _enroll_dashboard(self):
        """Attach a verified dashboard session to the same SELF policy as QR enrollment."""
        source = self.dashboard_template
        stamp = self.accounts.generation(source)
        excluded = set(self.services.profiles) | {r['ref'] for r in self.routes}
        labels = {signal['label'] for signal in self.services.signal_lists.base.values()}
        with closing(self.accounts.connect()) as db:
            if not account_is_current(db, source, stamp):
                return
            if db.execute('SELECT count(*) FROM dot_automations').fetchone()[0] >= MAX_AUTOMATIONS:
                return
            enrolled = {row[0] for row in db.execute('SELECT jid FROM owner_auto_phones')}
            candidates = db.execute("""
                SELECT ref, request_key FROM accounts
                WHERE ref NOT IN (SELECT ref FROM deleting)
                  AND ref NOT IN (SELECT target FROM owner_auto_phones)
                  AND 'owner-phone-' || ref NOT IN (SELECT key FROM dot_automations)
                ORDER BY ref""").fetchall()
        for ref, generation in candidates:
            if ref in excluded or ref not in self.accounts.allocatable_slots or ref.upper() in labels:
                continue
            with self.live.account_locks[ref]:
                if self.sessions.health(ref) != 'Logged in':
                    continue
                jid = paired_identity(self.live.storage, ref)
                if not jid or jid in enrolled or any(other != ref and (self.live.storage/other).is_dir()
                                  and paired_identity(self.live.storage, other) == jid
                                  for other, _ in self.accounts.list()):
                    continue
                owner_phone_policy.grant_windows(self.services.profiles[source], active=True)
                profile = self._profile(source, ref, jid, generation)
                # Stop only this unconfigured worker. Verify the persisted phone
                # again after the session writer exits, before binding authority.
                self.live.stop_for_policy_reload(ref)
                if paired_identity(self.live.storage, ref) != jid:
                    continue
                previous = self.library.routes
                try:
                    with closing(self.accounts.connect()) as db, db:
                        db.execute('BEGIN IMMEDIATE')
                        if (not account_is_current(db, ref, generation)
                                or not account_is_current(db, source, stamp)
                                or db.execute('SELECT 1 FROM dot_automations WHERE key=?',
                                              ('owner-phone-' + ref,)).fetchone()
                                or db.execute('SELECT 1 FROM owner_auto_phones WHERE jid=?', (jid,)).fetchone()):
                            continue
                        db.execute('INSERT INTO owner_auto_phones VALUES(?,?,?,?,?)',
                                   (ref, generation, source, stamp, jid))
                        self.library.routes = previous | {ref}
                        self._save_responder(db, ref, generation)
                except Exception:
                    self.library.routes = previous
                    raise
                self._paths(ref)
                self.expected = jid
                self.activated = False
                self.activation = (ref, generation, profile)
                self.live.bound_routes.add(ref)
                return

    def _promote(self, action, source, source_generation, generation):
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if not account_is_current(db,source,source_generation) or self.destination.exists():
                raise ValueError('Pairing scope changed')
            if self.automatic:
                template, stamp = self.templates.get(source, (source, source_generation))
                if not account_is_current(db,template,stamp):
                    raise ValueError('Pairing template changed')
                db.execute('INSERT INTO owner_auto_phones VALUES(?,?,?,?,?)',
                           (self.target,generation,template,stamp,self.expected))
            db.execute('INSERT INTO accounts VALUES(?,?,?)',(self.target,self.label,generation))
            db.executemany("INSERT INTO signal_edits VALUES(?,?,'names',?,1)",
                           [(self.target,generation,name) for name in DEFAULT_NAMES])
            db.execute("UPDATE owner_pairing_jobs SET state='linked' WHERE action=?", (action,))
            self._save_responder(db, self.target, generation)
            if time.monotonic() >= self.deadline:
                raise PairingExpired
            self.staged.rename(self.destination)

    def _ready(self, generation, ref, *, private, language):
        expected = self.managed.get(ref) if self.automatic else self.expected
        label = dict(self.accounts.list()).get(ref)
        if (not expected or not label or (ref == self.target and not self.activated) or self.accounts.generation(ref) != generation or ref in self.accounts.deleting()
                or self.sessions.health(ref) != 'Logged in'
                or ref not in self.live.source_handlers
                or paired_identity(self.live.storage,ref) != expected):
            return dict(state='linked')
        names = self.live.profiles[ref]['signal']['invocation_names'].split(',')
        publisher = self.live.publishers.get(ref)
        if (not all(name in names for name in DEFAULT_NAMES) or publisher is None
                or publisher.stop.is_set() or not publisher.thread.is_alive()):
            return dict(state='linked')
        if self.automatic:
            try:
                owner_phone_policy.grant_windows(self.live.profiles[ref], active=True)
            except ValueError:
                return dict(state='linked')
        invocations = dict(first=DEFAULT_NAMES[0], second=DEFAULT_NAMES[1])
        if not private:
            return dict(state='ready', introduction=translate('pairing.welcome', language, **invocations))
        suffix = expected.split('@')[0][-4:]
        return dict(state='ready', account_ref=ref, display_name=label,
                    introduction=translate('pairing.welcome_private', language, label=label, suffix=suffix, **invocations))
