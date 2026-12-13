"""Owner-only enrollment with automatic or fixed SELF provisioning. Only the requesting owner's SELF receives the QR."""
from contextlib import closing
import base64
import re
import secrets
import shutil
from threading import Lock
import time

from accounts import MAX_ACCOUNT_NAME_CHARS, account_is_current
from archive_client import paired_identity, paired_label
import owner_phone_policy
from automation_schema import tool
from invocation_provider import InvocationProvider
from runtime_config import PROCESS_SHUTDOWN_SECONDS
from worker_sessions import WorkerSessions
from workers import Workers

DEFAULT_NAMES = ('העוזר האישי שלי', 'Botfather')
PAIR_SECONDS = 90
QR_START_SECONDS = 8
QR_POLL_SECONDS = .5
NAME = 'pair_owner_phone'


def schema(common):
    return tool(NAME, 'Only for an explicit request from the owner in SELF to link their own second phone. '
                'Begin once. The server sends the QR directly to SELF. Poll status with the same invocation '
                'until ready or expired. Finish with the returned introduction only on ready. Never retry an uncertain send.',
                {**common, 'operation': {'type':'string','enum':['begin','status','cancel']}})


class OwnerPairing:
    def __init__(self, services, config, routes, library):
        self.library = library
        self.accounts = services.accounts
        self.live = services.workers
        self.sessions = services.worker_sessions
        self.services = services
        self.routes = routes
        self.automatic = isinstance(config, dict) and set(config) == {'source'}
        self.managed = {}
        if self.automatic:
            self.source = config['source']
            self.target = self.expected = None
            required = {'invocation_start','invocation_finish','send_media'}
            if not any(r['ref'] == self.source and 'url' not in r and required <= set(r['tools']) for r in routes):
                raise ValueError('Native owner route required')
        else:
            self._fixed(services, config, routes)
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
            if self.activated and not db.execute("SELECT 1 FROM owner_pairing_jobs WHERE target=? AND generation=? AND state='linked'",
                    (self.target,self.accounts.generation(self.target))).fetchone():
                raise ValueError('Target belongs to an existing account')
            db.execute("UPDATE owner_pairing_jobs SET state='expired' WHERE state IN ('starting','waiting')")
            db.execute('CREATE TABLE IF NOT EXISTS owner_auto_phones '
                       '(target TEXT PRIMARY KEY, generation TEXT, source TEXT, source_generation TEXT, jid TEXT)')
            if self.automatic:
                for ref, generation, jid in db.execute(
                        'SELECT target,generation,jid FROM owner_auto_phones WHERE source=? AND source_generation=?',
                        (self.source,self.accounts.generation(self.source))):
                    if account_is_current(db,ref,generation):
                        if ref in services.profiles or any(r['ref']==ref for r in routes):
                            raise ValueError('Conflicting owner phone configuration')
                        if not (self.live.storage/ref).is_dir() or paired_identity(self.live.storage,ref) != jid:
                            # Never reconstruct cloud authority for a missing or replaced device.
                            continue
                        self._install(ref, jid, self._profile(ref,jid,generation))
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

    def _profile(self, ref, jid, generation):
        return owner_phone_policy.build(self.services.profiles[self.source],ref,jid,DEFAULT_NAMES,generation)

    def _install(self, ref, jid, profile):
        self.managed[ref] = jid
        lists = self.services.signal_lists
        lists.base[ref] = profile['signal']
        profile['signal'] = lists.signal(ref)
        self.services.profiles[ref] = profile
        self.routes.append(owner_phone_policy.route(ref))
        self.library.routes = self.library.routes | {ref}
        self.live.bound_routes.add(ref)

    def _allocate(self):
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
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

    def run(self, endpoint, generation, chat, action, operation, authorize):
        if endpoint.ref != self.source or paired_identity(self.live.storage, self.source) != chat:
            raise ValueError('Owner SELF required')
        with self.lock:
            authorize()
            if self.pending and time.monotonic() >= self.deadline:
                self._end('expired')
            with closing(self.accounts.connect()) as db:
                row = db.execute('SELECT generation,state,target FROM owner_pairing_jobs WHERE action=?',
                                 (action,)).fetchone()
            if row and not self.automatic and row[2] != self.target:
                raise ValueError('Different pairing target')
            if row and row[1] == 'linked':
                return self._ready(row[0], row[2])
            if row and action != self.pending:
                return dict(state=row[1])
            if operation == 'begin' and not row:
                if self.automatic and not self.pending:
                    if self.target and not self.activated and self.accounts.generation(self.target):
                        raise ValueError('Activation in progress')
                    self._allocate()
                if (self.pending or self.accounts.generation(self.target) or self.destination.exists()
                        or self.expected == chat or self.target in self.live.running):
                    raise ValueError('No empty pairing slot')
                for ref,_ in self.accounts.list():
                    if self.expected and (self.live.storage / ref).is_dir() and paired_identity(self.live.storage,ref) == self.expected:
                        raise ValueError('Phone already linked')
                with closing(self.accounts.connect()) as db, db:
                    db.execute("INSERT INTO owner_pairing_jobs VALUES(?,?,?,'starting')",
                               (action,self.target,secrets.token_hex(24)))
                self.pending = action
                self.deadline = time.monotonic() + PAIR_SECONDS
                try:
                    return self._send(endpoint, chat, authorize)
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
                if not re.fullmatch(r'[1-9][0-9]{6,14}@s\.whatsapp\.net',jid or '') or jid == chat:
                    return self._end('identity_mismatch')
                if any((self.live.storage/ref).is_dir() and paired_identity(self.live.storage,ref)==jid
                       for ref,_ in self.accounts.list()):
                    return self._end('already_linked')
                self.expected = jid
                self.label = paired_label(self.stage.storage,self.target) or 'WhatsApp • ' + jid.split('@')[0][-4:]
            if paired_identity(self.stage.storage,self.target) != self.expected:
                return self._end('identity_mismatch')
            self.stage._stop_account(self.target, PROCESS_SHUTDOWN_SECONDS)
            try:
                authorize()
            except Exception:
                self._end('cancelled')
                raise
            if time.monotonic() >= self.deadline:
                return self._end('expired')
            try:
                if self.automatic:
                    self.prepared = self._profile(self.target,self.expected,row[0])
                    self.library.routes = self.library.routes | {self.target}
                self._promote(action, generation, row[0])
            except Exception:
                if not self.accounts.generation(self.target) and self.destination.exists() and not self.staged.exists():
                    self.destination.rename(self.staged)
                self._end('unconfirmed')
                raise
            self.pending = None
            return dict(state='linked')

    def _send(self, endpoint, chat, authorize):
        self.stage.running[self.target] = self.stage._start(self.target)
        until = time.monotonic() + QR_START_SECONDS
        while time.monotonic() < until:
            qr = self.reader.pairing_qr(self.target)
            if qr.status == 200 and qr.body.startswith(b'\x89PNG\r\n\x1a\n'):
                break
            time.sleep(QR_POLL_SECONDS)
        else:
            return self._end('unavailable')
        authorize()
        caption = ('🤖 קישור הטלפון הנוסף שלך לשרת WhatsApp MCP. הקישור מעניק לשרת גישה לחשבון ולהודעות. '
                   'אין להעביר את הקוד. בטלפון הנוסף בחר מכשירים מקושרים ← קישור מכשיר וסרוק כעת.')
        result = endpoint.call_tool('send_media',dict(recipient=chat,kind='image',mime_type='image/png',
                                    data=base64.b64encode(qr.body).decode('ascii'),caption=caption))
        if result.get('isError'):
            return self._end('unconfirmed')
        InvocationProvider._receipt(chat,result.get('structuredContent') or {})
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE owner_pairing_jobs SET state='waiting' WHERE action=?", (self.pending,))
        return dict(state='waiting', expires_in_seconds=max(0,int(self.deadline-time.monotonic())))

    def _promote(self, action, source_generation, generation):
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if not account_is_current(db,self.source,source_generation) or self.destination.exists():
                raise ValueError('Pairing scope changed')
            if self.automatic:
                db.execute('INSERT INTO owner_auto_phones VALUES(?,?,?,?,?)',
                           (self.target,generation,self.source,source_generation,self.expected))
            db.execute('INSERT INTO accounts VALUES(?,?,?)',(self.target,self.label,generation))
            db.executemany("INSERT INTO signal_edits VALUES(?,?,'names',?,1)",
                           [(self.target,generation,name) for name in DEFAULT_NAMES])
            db.execute("UPDATE owner_pairing_jobs SET state='linked' WHERE action=?", (action,))
            # A new generation cannot inherit an existing automation's immutable bindings.
            definition = dict(schema_version=1, name='Owner phone ' + self.target,
                instructions='Use the current assigned personal responder for verified owner SELF only. '
                             'Never delegate or broaden scope. Require a receipt for delivery.',
                accounts=[self.target], routes=[dict(account_ref=self.target)], triggers=[],
                dependencies=[], extensions={}, intended_enabled=True)
            self.library.save(db,self.key,dict(revision=0,definition=definition),None,
                              {self.target:generation})
            self.staged.rename(self.destination)

    def _ready(self, generation, ref):
        expected = self.managed.get(ref) if self.automatic else self.expected
        label = dict(self.accounts.list()).get(ref)
        if (not expected or not label or (ref == self.target and not self.activated) or self.accounts.generation(ref) != generation or ref in self.accounts.deleting()
                or self.sessions.health(ref) != 'Logged in'
                or ref not in self.live.source_handlers
                or paired_identity(self.live.storage,ref) != expected):
            return dict(state='linked')
        names = self.live.profiles[ref]['signal']['invocation_names'].split(',')
        if not all(name in names for name in DEFAULT_NAMES):
            return dict(state='linked')
        suffix = expected.split('@')[0][-4:]
        return dict(state='ready',account_ref=ref, display_name=label,
                    introduction=f'🤖 שלום! WhatsApp MCP מחובר ופועל עבור {label} (מספר המסתיים ב־{suffix}). '
                    f'בצ׳אט העצמי של החשבון החדש כתבו {DEFAULT_NAMES[0]} או {DEFAULT_NAMES[1]} ואחר כך את השאלה. '
                    f'לדוגמה: {DEFAULT_NAMES[0]} מה שלומך?')
