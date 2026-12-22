"""Keep each account's invocation socket, alias registry and Slack credentials together."""
import member_admission
from invocation_identity import invocation_action_key
from slack_transport import valid_webhook
from watch_registry import MAX_SIGNAL_BATCH, validated_watches
from invocation_timing import INVOCATION_WINDOW_SECONDS
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import socket
import sqlite3
from threading import Event, Thread


def validate_signal(config):
    if not isinstance(config, dict) or config.keys() - {
            'webhook', 'bot_token', 'channel', 'label', 'invocation_names', 'watches'}:
        raise ValueError('Invalid account signal settings')
    fields = ('webhook', 'bot_token', 'channel', 'label', 'invocation_names')
    if not all(isinstance(config.get(k, ''), str) for k in fields):
        raise ValueError('Invalid account signal field')
    if not re.fullmatch(r'[A-Z][A-Z0-9_-]{0,31}', config.get('label', '')):
        raise ValueError('Account signal label required')
    if not config.get('invocation_names', '').strip():
        raise ValueError('Invocation names required')
    bot = config.get('bot_token')
    if bot:
        if not bot.startswith('xoxb-') or not re.fullmatch(r'[CG][A-Z0-9]+', config.get('channel', '')):
            raise ValueError('Invalid Slack bot configuration')
    elif config.get("webhook") and not valid_webhook(config.get('webhook', '')):
        raise ValueError('Invalid Slack webhook configuration')
    validated_watches('', config.get('watches', {}), MAX_SIGNAL_BATCH)


class InvocationSourceSocket:
    """Consume private source envelopes locally; pass existing Slack signals through."""

    def __init__(self, sock, accounts, ref, generation, on_source=None, queue_routes=None, member_provider=None):
        self.member_provider = member_provider
        self.queue_dirty = False
        self.queue_routes = queue_routes or {}
        self.sock = sock
        self.on_source = on_source
        self.pending_sources = {}
        self.pending_refs = {}
        self.accounts = accounts
        self.ref = ref
        self.generation = generation
        with closing(accounts.connect()) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS invocation_sources ('
                       'account TEXT, generation TEXT, chat TEXT, message_id TEXT, kind TEXT, '
                       'source_time TEXT, observed INTEGER, PRIMARY KEY '
                       '(account,generation,chat,message_id,kind,source_time))')

            db.execute('CREATE TABLE IF NOT EXISTS invocation_event_refs ('
                       'ref TEXT PRIMARY KEY,account TEXT,generation TEXT,chat TEXT,message_id TEXT,'
                       'kind TEXT,source_time TEXT,observed INTEGER)')
            db.execute('CREATE TABLE IF NOT EXISTS participant_sources (account TEXT,generation TEXT,chat TEXT,'
                       'message_id TEXT,kind TEXT,source_time TEXT,grant_id TEXT,'
                       'PRIMARY KEY(account,generation,chat,message_id,kind,source_time))')

    def recv(self, size):
        data = self.sock.recv(size + 1)
        if len(data) > size:
            return b''
        if data.startswith((b'CANCEL1', b'CANCEL2')):
            from invocation_removal import consume
            try:
                removed = consume(self.accounts, self.ref, self.generation, data, self.queue_routes)
                if removed:
                    chat, mid, event_ref = removed
                    from invocation_queue import trace_wake
                    trace_wake(event_ref, "cancelled_by_reaction")
                    self.pending_refs.pop(event_ref, None)
                    self.pending_sources.pop((chat,mid), None)
                    self.queue_dirty = True
            except (ValueError, OverflowError, sqlite3.Error):
                print('Invocation removal unavailable', flush=True)
            return b''
        if not data.startswith((b'SOURCE1 ', b'SOURCE2 ')):
            if data.startswith(b'INVOKE:') and data[7:].decode('ascii', 'replace') in self.queue_routes:
                return b''  # The paired SOURCE envelope owns this wake.
            return data
        delegated = data.startswith(b'SOURCE2 ')
        match = re.fullmatch(rb'SOURCE[12] (new|edit|reaction) ([0-9T:.Z-]{20,35}) ([A-Za-z0-9_-]{1,128}) '
                             rb'([0-9]+(?:-[0-9]+)?@(?:s\.whatsapp\.net|lid|g\.us))(?: ([0-9]+@(?:lid|s\.whatsapp\.net)))?', data)
        if not match or delegated != bool(match.group(5)):
            return b''
        kind, stamp, message_id, chat = (part.decode('ascii') for part in match.groups()[:4])
        now = int(datetime.now(timezone.utc).timestamp())
        try:
            source = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
            if not stamp.endswith('Z') or not 0 <= now - int(source.timestamp()) <= INVOCATION_WINDOW_SECONDS:
                return b''
        except (ValueError, OverflowError):
            return b''
        try:
            with closing(self.accounts.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                # A second delivery of the original message may carry a different
                # envelope timestamp. Only an explicit edit is a new version.
                if kind == 'new' and db.execute(
                        'SELECT 1 FROM invocation_sources WHERE account=? AND generation=? '
                        'AND chat=? AND message_id=? AND observed>=?',
                        (self.ref, self.generation, chat, message_id, now-INVOCATION_WINDOW_SECONDS)).fetchone():
                    return b''
                if delegated:
                    event_ref = member_admission.admit(
                        db, self.ref, self.generation, chat, match.group(5).decode('ascii'),
                        message_id, kind, stamp, int(source.timestamp()), feedback=self.member_provider is not None)
                else:
                    from voice_window import prune_sources
                    prune_sources(db, now)
                    inserted = db.execute('INSERT OR IGNORE INTO invocation_sources '
                               'SELECT ref, request_key, ?, ?, ?, ?, ? FROM accounts '
                               'WHERE ref=? AND request_key=? AND ref NOT IN (SELECT ref FROM deleting)',
                               (chat, message_id, kind, stamp, now, self.ref, self.generation)).rowcount
                    if inserted:
                        event_ref = secrets.token_hex(16)
                        db.execute('INSERT INTO invocation_event_refs VALUES(?,?,?,?,?,?,?,?)',
                                   (event_ref,self.ref,self.generation,chat,message_id,kind,stamp,now))
                        if chat in self.queue_routes:
                            from invocation_queue import enqueue
                            action = invocation_action_key(self.ref,self.generation,chat,message_id,(kind,stamp))
                            if kind == 'edit':
                                # Supersede older queued versions only before any action reservation.
                                db.execute("""DELETE FROM invocation_queue WHERE account=? AND generation=? AND chat=?
                                    AND event_ref IN (SELECT ref FROM invocation_event_refs WHERE account=? AND generation=?
                                        AND chat=? AND message_id=? AND ref<>? AND julianday(source_time)<=julianday(?))
                                    AND NOT EXISTS(SELECT 1 FROM automation_actions WHERE action=invocation_queue.action)""",
                                    (self.ref,self.generation,chat,self.ref,self.generation,chat,message_id,event_ref,stamp))
                            enqueue(db,self.queue_routes[chat],self.ref,self.generation,chat,action,event_ref,int(source.timestamp())+INVOCATION_WINDOW_SECONDS)
            if delegated:
                if event_ref and self.member_provider is not None:
                    member_admission.mark_received(self.accounts, self.member_provider, event_ref, chat, message_id)
                return b''
        except sqlite3.Error:
            print('Invocation source recording unavailable', flush=True)
            return b''
        if inserted:
            if chat in self.queue_routes:
                from invocation_queue import trace_wake
                self.queue_dirty = True
                trace_wake(event_ref, "queued", source_ms=int(source.timestamp()*1000))
            self.pending_refs = {k:v for k,v in self.pending_refs.items() if v[1]>=now-INVOCATION_WINDOW_SECONDS}
            self.pending_refs[event_ref] = (chat, now)
        if inserted and self.on_source:
            # Match a batched Slack rejection only to fresh sources from this publisher.
            self.pending_sources = {key: ts for key, ts in self.pending_sources.items() if ts >= now-INVOCATION_WINDOW_SECONDS}
            self.pending_sources[(chat,message_id)] = now
            self.on_source(chat, message_id)
        return ('INVOKE:' + chat).encode('ascii') if inserted and kind == 'reaction' and chat not in self.queue_routes else b''

    def reference_for(self, batch):
        if len(batch) == 1:
            chat = batch[0].decode('ascii')[7:]
            refs = [key for key,(target,stamp) in self.pending_refs.items()
                    if target == chat and stamp >= datetime.now(timezone.utc).timestamp()-INVOCATION_WINDOW_SECONDS]
            if len(refs) == 1:
                return refs[0]
        return None

    def delivery_result(self, batch, rejected):
        chats = {event.decode('ascii')[7:] for event in batch}
        self.pending_refs = {k:v for k,v in self.pending_refs.items() if v[0] not in chats}
        for chat, mid in list(self.pending_sources):
            if chat in chats:
                del self.pending_sources[(chat,mid)]
                if rejected:
                    self.on_source(chat, mid, failed=True)

    def settimeout(self, timeout):
        self.sock.settimeout(timeout)

    def close(self):
        self.sock.close()


class SignalPublisher:
    def __init__(self, config, slot, uid, source_binding=None, routing=None):
        from slack_signal import run
        self.stop = Event()
        self.path = Path(slot) / 'dot-events.sock'
        # The root-owned slot directory permits only its own worker to traverse.
        if self.path.is_socket():
            self.path.unlink()
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            sock.bind(str(self.path))
            os.chown(self.path, uid, uid)
            self.path.chmod(0o600)
            receiver = InvocationSourceSocket(sock, *source_binding) if source_binding else sock
            def publish():
                with sock:
                    run('', config.get('webhook', ''), '', self.stop, config.get('bot_token', ''),
                        config.get('channel', ''), json.dumps(config.get('watches', {})), receiver,
                        config['label'], self.path.parent / 'slack-watch-chats.json', (uid, uid), routing=routing)
            self.thread = Thread(target=publish, daemon=True)
            self.thread.start()
        except BaseException:
            sock.close()
            raise

    def close(self):
        self.stop.set()
        self.thread.join(timeout=10)
