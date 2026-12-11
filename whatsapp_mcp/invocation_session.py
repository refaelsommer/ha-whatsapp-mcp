"""Durable invocation delivery state, owned by the shared app."""
from contextlib import closing
from hashlib import sha256
from threading import BoundedSemaphore, Event, Lock, Thread
import time

from invocation_provider import mark_reply_ready
from invocation_timing import TYPING_LIFETIME_SECONDS, TYPING_REFRESH_SECONDS
from invocation_identity import fenced_action, invocation_action_key


class InvocationTyping:
    """Refresh only while the exact preparation remains owned and authorized."""
    def __init__(self, provider, interval=TYPING_REFRESH_SECONDS, lifetime=TYPING_LIFETIME_SECONDS):
        self.provider = provider
        self.interval = interval
        self.lifetime = lifetime
        self.lock = Lock()
        self.active = {}

    def start(self, chat, action, valid):
        stop = Event()
        deadline = time.monotonic() + self.lifetime
        with self.lock:
            previous = self.active.get(chat)
            if previous:
                previous[1].set()
            self.active[chat] = (action, stop)
            try:
                self.provider.typing(chat, True)
            except Exception:
                self.active.pop(chat, None)
                self._stop_typing(chat)
                raise
        def refresh():
            try:
                while not stop.wait(min(self.interval, max(0, deadline - time.monotonic()))):
                    with self.lock:
                        if self.active.get(chat) != (action, stop) or time.monotonic() >= deadline:
                            break
                        status = valid()
                        if not status or isinstance(status, dict) and not status['verified']:
                            if isinstance(status, dict) and status.get('deleted'):
                                del self.active[chat]
                            break
                        self.provider.typing(chat, True)
            except Exception:
                # Losing the registry or the provider ends this presence refresh.
                print('Invocation typing refresh unavailable', flush=True)
            finally:
                self.finish(chat, action, expected_stop=stop)
        Thread(target=refresh, daemon=True).start()

    def finish(self, chat, action, *, silent=False, expected_stop=None):
        with self.lock:
            current = self.active.get(chat)
            if current and current[0] == action and (expected_stop is None or current[1] is expected_stop):
                current[1].set()
                del self.active[chat]
                if not silent:
                    self._stop_typing(chat)

    def _stop_typing(self, chat):
        # Presence cleanup cannot invalidate a receipt or hide a delivery error.
        try:
            self.provider.typing(chat, False)
        except Exception:
            print('Invocation typing cleanup unconfirmed', flush=True)


class InvocationSession:
    def __init__(self, library, provider):
        self.library = library
        self.provider = provider
        self.ref = provider.endpoint.ref
        self.indicator = InvocationTyping(provider)
        self.receive_slots = BoundedSemaphore(8)
        self.reaction_order = Lock()
        with closing(library.accounts.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS invocation_delivery (
                action TEXT PRIMARY KEY, automation TEXT, epoch INTEGER, state TEXT,
                ack TEXT, quote TEXT, final_hash TEXT, receipt TEXT)""")

    def receive(self, generation, chat, source_id, verify, *, failed=False, event=None):
        """Best-effort receipt indicator. Never hold up the Slack publisher."""
        if not self.receive_slots.acquire(blocking=False):
            return
        def mark():
            try:
                if not verify()['verified']:
                    return
                self.provider.verify_send_scope(chat, source_id)
                action = invocation_action_key(self.ref, generation, chat, source_id,event)
                with self.reaction_order, closing(self.library.accounts.connect()) as db, db:
                    db.execute('CREATE TABLE IF NOT EXISTS invocation_seen (action TEXT PRIMARY KEY, failed INTEGER NOT NULL)')
                    if db.execute('SELECT 1 FROM invocation_delivery WHERE action=?', (action,)).fetchone():
                        return
                    claimed = db.execute('INSERT INTO invocation_seen VALUES (?,?) ON CONFLICT(action) '
                        'DO UPDATE SET failed=1 WHERE excluded.failed=1 AND invocation_seen.failed=0',
                        (action,int(failed))).rowcount
                    if not claimed:
                        return
                    db.commit()
                    self.provider.reaction(chat, source_id, "❌" if failed else "👀")
            except Exception:
                print('Invocation receipt indicator unavailable', flush=True)
            finally:
                self.receive_slots.release()
        thread = Thread(target=mark, daemon=True)
        thread.start()
        return thread

    def start(self, key, generation, chat, source_id, event, token, epoch, language,
              editable, quote_required, verify):
        if language not in ('en', 'he'):
            raise ValueError('Unsupported invocation language')
        # verify is the trusted account-local scope/archive check, never a tool argument.
        timings = {'server_received_utc_ms': time.time_ns() // 1_000_000}
        verified = verify()
        if not verified['verified']:
            raise ValueError('Unverified invocation')
        timings["source_verified_utc_ms"] = time.time_ns() // 1_000_000
        self.provider.verify_send_scope(chat, source_id)
        timings['scope_verified_utc_ms'] = time.time_ns() // 1_000_000
        result = self.library.reserve_verified_invocation(
            key, self.ref, generation, chat, source_id, token, epoch, source_event=event)
        timings['action_reserved_utc_ms'] = time.time_ns() // 1_000_000
        action = result['action_key']
        runtime = result['runtime_key']
        epoch = result['lease']['epoch']
        with closing(self.library.accounts.connect()) as db, db:
            inserted = result['may_execute'] and db.execute(
                "INSERT OR IGNORE INTO invocation_delivery(action,automation,epoch,state) VALUES(?,?,?,'starting')",
                (action,runtime,epoch)).rowcount
            if not inserted:
                row = db.execute('SELECT state,ack FROM invocation_delivery WHERE action=? AND automation=? AND epoch=?',
                                 (action,runtime,epoch)).fetchone()
                return dict(action=action,epoch=epoch,state=row[0] if row else 'reconcile',ack=row[1] if row else None)
        try:
            def still_owned():
                with closing(self.library.accounts.connect()) as db:
                    active = db.execute(
                        "SELECT 1 FROM automation_runtime r JOIN invocation_delivery d ON d.automation=r.key "
                        "JOIN accounts a ON a.ref=? AND a.request_key=? WHERE r.key=? AND d.action=? "
                        "AND d.state IN ('starting','preparing') AND r.epoch=? AND r.expires>unixepoch() "
                        "AND r.owner=? AND NOT EXISTS(SELECT 1 FROM deleting WHERE ref=a.ref)",
                        (self.ref,generation,runtime,action,epoch,sha256(token.encode()).hexdigest())).fetchone()
                if not active:
                    return {'verified':False}
                return verify()
            reactions = {}
            self.indicator.start(chat, action, still_owned)
            timings['typing_accepted_utc_ms'] = time.time_ns() // 1_000_000
            with self.reaction_order:
                reactions["🤔"] = self.provider.reaction(chat, source_id, "🤔")
            with closing(self.library.accounts.connect()) as db, db:
                if not db.execute("UPDATE invocation_delivery SET state='preparing' WHERE action=? AND state='starting'", (action,)).rowcount:
                    raise ValueError("Invocation was closed during start")
            source = {field:verified[field] for field in ('owner_name','source_text','source_group_name','trigger_kind','target_message','reply_to') if field in verified}
            from cloud_catalog import requesting_only
            if runtime != key or not requesting_only.get():
                source.update(checkpoint=result['checkpoint'], checkpoint_revision=result['checkpoint_revision'])
            return dict(**source,action=action,epoch=epoch,state='preparing',lease_expires=result['lease']['expires'],ack=None,reactions=reactions,timings=timings,accepted_at_ms=time.time_ns()//1000000)
        except Exception:
            self.indicator.finish(chat, action)
            raise

    def cancel_obsolete(self, db, runtime, chat, action, token, epoch, reason='source_deleted'):
        row = db.execute('SELECT state,final_hash,receipt FROM invocation_delivery '
                         'WHERE action=? AND automation=? AND epoch=?',(action,runtime,epoch)).fetchone()
        if row != ('preparing',None,None):
            raise ValueError('Invocation unavailable or requires reconciliation')
        fence = dict(executor_token=token, epoch=epoch)
        db.execute("UPDATE invocation_delivery SET state='cancelled' WHERE action=?", (action,))
        self.library.state.call(db,'automation_action',runtime,dict(fence,operation='complete',
            action_key=action,evidence={'outcome':'cancelled','reason':reason}))
        self.library.state.call(db,'automation_lease',runtime,dict(fence,operation='release'))
        self.indicator.finish(chat,action,silent=True)
        return dict(state='cancelled',reason=reason,action_state='complete',expires=0,lease_released=True)

    def cancel(self, key, generation, chat, source_id, token, epoch, checkpoint_revision, checkpoint, *, deleted=False, release=False):
        """Stop preparation without dispatching a final message or replaying an uncertain send."""
        with closing(self.library.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            action = fenced_action(db,self.ref,generation,chat,source_id,token,epoch)
            runtime = self.library.delivery_key(db,key,action)
            self.library.state.call(db,'automation_lease',runtime,dict(operation='renew',executor_token=token,epoch=epoch))
            if deleted:
                return self.cancel_obsolete(db,runtime,chat,action,token,epoch)
            row = db.execute('SELECT state FROM invocation_delivery WHERE action=? AND automation=? AND epoch=?',
                             (action,runtime,epoch)).fetchone()
            if not row or row[0] not in ('preparing','cancelled'):
                raise ValueError('Invocation cannot be cancelled without reconciliation')
            db.execute("UPDATE invocation_delivery SET state='cancelled' WHERE action=?", (action,))
        self.indicator.finish(chat,action)
        reactions = {"❌": self.provider.reaction(chat, source_id, "❌")} if row[0] == "preparing" else {}
        saved = self.library.finish_invocation_action(key,self.ref,generation,chat,source_id,token,epoch,
                                                     {'outcome':'cancelled'},checkpoint_revision,checkpoint,release)

        return dict(reactions=reactions, **saved)

    def finish(self, key, generation, chat, source_id, token, epoch, text, checkpoint_revision,
               checkpoint, verify, *, event=None, release=False):
        if not isinstance(text,str) or not text.startswith('🤖') or not text[1:].strip():
            raise ValueError('Expected AI-identified final response')
        timings = {'finish_received_utc_ms': time.time_ns() // 1_000_000}
        fingerprint = sha256(text.encode()).hexdigest()
        # Revalidate the route and executor before reserving the final dispatch.
        verified = verify()
        if not verified['verified'] and not verified.get('deleted'):
            raise ValueError('Unverified invocation')
        with closing(self.library.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            action = fenced_action(db,self.ref,generation,chat,source_id,token,epoch)
            runtime = self.library.delivery_key(db,key,action)
            self.library.state.call(db,'automation_lease',runtime,dict(operation='renew',executor_token=token,epoch=epoch))
            row = db.execute('SELECT state,ack,final_hash,receipt FROM invocation_delivery '
                             'WHERE action=? AND automation=? AND epoch=?',(action,runtime,epoch)).fetchone()
            if verified.get('deleted'):
                return self.cancel_obsolete(db,runtime,chat,action,token,epoch)
            if not row or row[0] not in ('preparing','confirmed') or row[2] not in (None,fingerprint):
                raise ValueError('Invocation unavailable or requires reconciliation')
            if (row[0]=='preparing' and event is not None and
                    action != invocation_action_key(self.ref,generation,chat,source_id,event)):
                return self.cancel_obsolete(db,runtime,chat,action,token,epoch,'source_edited')
            if runtime != key and row[0]=='preparing':
                # Validate the checkpoint before any external send. The lane lease
                # remains fenced through finish and other lanes have separate rows.
                from automation_state import AUTOMATION_RECORD_BYTES, encode
                encode(checkpoint, AUTOMATION_RECORD_BYTES)
                current, = db.execute('SELECT revision FROM automation_runtime WHERE key=?',(runtime,)).fetchone()
                if checkpoint_revision != current:
                    raise ValueError('Use checkpoint_revision returned by invocation_start')
            state, ack, _, receipt = row
            if state == 'preparing':
                db.execute("UPDATE invocation_delivery SET state='finishing',final_hash=? WHERE action=?",
                           (fingerprint,action))
        reactions = {}
        try:
            if state == 'preparing':
                # Person B's worker requires an explicit quote even for adjacent replies.
                quote = source_id if self.ref == 'person-b' or verified.get('later_message') is not False else None
                reactions["✅"] = mark_reply_ready(self.provider, chat, source_id)
                receipt = (self.provider.edit(chat,ack,text) if ack else
                           self.provider.send(chat,text,quote))
                timings['final_accepted_utc_ms'] = time.time_ns() // 1_000_000
                with closing(self.library.accounts.connect()) as db, db:
                    db.execute("UPDATE invocation_delivery SET state='confirmed',receipt=? WHERE action=?", (receipt,action))
            saved = self.library.finish_invocation_action(key,self.ref,generation,chat,source_id,token,epoch,
                                                         {'receipt':receipt},checkpoint_revision,checkpoint,release)
        except Exception:
            # A provider error can arrive after acceptance. Preserve the fingerprint for
            # reconciliation; it is now safe for an administrator to abandon this action.
            with closing(self.library.accounts.connect()) as db, db:
                db.execute("UPDATE invocation_delivery SET state='interrupted' WHERE action=? AND state='finishing'", (action,))
            raise
        finally:
            self.indicator.finish(chat, action)
        timings['cleanup_completed_utc_ms'] = time.time_ns() // 1_000_000
        return dict(receipt=receipt, timings=timings, reactions=reactions, **saved)
