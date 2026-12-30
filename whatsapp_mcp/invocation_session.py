"""Durable invocation delivery state, owned by the shared app."""
from contextlib import closing
from hashlib import sha256
from threading import BoundedSemaphore
import time
import sqlite3

from keyed_locks import KeyedLocks
from invocation_provider import mark_reply_ready, mark_thinking
from invocation_feedback import InvocationTyping, start_receipt_worker
from invocation_timing import OWNER_RECEIPT_WORKERS, wait_after_reaction
from invocation_identity import fenced_action, invocation_action_key
from invocation_queue import was_emptied


# Account-local policy reloads can replace a session while its receipt worker is
# still running. Serialize the old and new transports for the same destination.
_reaction_order = KeyedLocks()


class InvocationSession:
    def __init__(self, library, provider):
        self.library = library
        self.provider = provider
        self.ref = provider.endpoint.ref
        self.indicator = InvocationTyping(provider)
        self.receive_slots = BoundedSemaphore(OWNER_RECEIPT_WORKERS)

    def reaction_lock(self, generation, chat):
        return _reaction_order.for_key((self.ref, generation, chat))

    def claim_receipt(self, action, failed=False, *, starting=None):
        """One durable claim across the first-chat socket and ordinary scoped tool."""
        with closing(self.library.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if was_emptied(db, action):
                return False
            db.execute('CREATE TABLE IF NOT EXISTS invocation_seen (action TEXT PRIMARY KEY, failed INTEGER NOT NULL)')
            # Background workers must never overwrite thinking. Only the fresh
            # reservation holder can fill a missed receipt before its own thinking.
            delivery = db.execute('SELECT automation,epoch,state FROM invocation_delivery WHERE action=?',
                                  (action,)).fetchone()
            if starting is None:
                if delivery is not None:
                    return False
            elif failed or delivery is None or tuple(delivery) != (*starting, 'starting'):
                return False
            # Before both transports shared this claim, the fixed notice journal
            # alone could hold an accepted or uncertain receipt or a later phase.
            if (not failed and db.execute("SELECT 1 FROM sqlite_master WHERE name='invocation_approval_notices'").fetchone()
                    and db.execute('SELECT 1 FROM invocation_approval_notices WHERE action=?',(action,)).fetchone()):
                return False
            return bool(db.execute('INSERT INTO invocation_seen VALUES (?,?) ON CONFLICT(action) '
                'DO UPDATE SET failed=1 WHERE excluded.failed=1 AND invocation_seen.failed=0',
                (action,int(failed))).rowcount)

    def begin_reactions(self, chat, source_id, action, *, claim, starting=None):
        """Caller holds the chat reaction lock across receipt and thinking."""
        reactions = {}
        if claim and getattr(self.provider, 'reactions', False):
            try:
                if self.claim_receipt(action, starting=starting):
                    reactions["👀"] = self.provider.reaction(chat, source_id, "👀")
                    if reactions["👀"] in ('accepted', 'unconfirmed'):
                        wait_after_reaction()
            except sqlite3.Error:
                print('Invocation receipt claim unavailable', flush=True)
        with closing(self.library.accounts.connect()) as db:
            if was_emptied(db, action):
                raise ValueError('Invocation was closed during start')
        reactions["🤔"] = mark_thinking(self.provider, chat, source_id)
        return reactions

    def receive(self, generation, chat, source_id, verify, *, failed=False, event=None):
        """Best-effort receipt indicator. Never hold up the Slack publisher."""
        def mark():
            try:
                if not verify()['verified']:
                    return
                self.provider.verify_send_scope(chat, source_id)
                action = invocation_action_key(self.ref, generation, chat, source_id,event)
                with self.reaction_lock(generation, chat):
                    if not self.claim_receipt(action, failed):
                        return
                    self.provider.reaction(chat, source_id, "❌" if failed else "👀")
            except Exception:
                print('Invocation receipt indicator unavailable', flush=True)
        return start_receipt_worker(self.receive_slots, mark)

    def start(self, key, generation, chat, source_id, event, token, epoch, language,
              editable, quote_required, verify, *, event_ref=None, image_allowed=False):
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
            key, self.ref, generation, chat, source_id, token, epoch, source_event=event, event_ref=event_ref)
        if result.get('state') == 'queued':
            return result
        timings['action_reserved_utc_ms'] = time.time_ns() // 1_000_000
        action = result['action_key']
        runtime = result['runtime_key']
        epoch = result['lease']['epoch']
        previous = result['previous_delivery']
        if previous is not None:
            return dict(action=action, epoch=epoch, state=previous[0], ack=previous[1])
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
            self.indicator.start(chat, action, still_owned)
            timings['typing_accepted_utc_ms'] = time.time_ns() // 1_000_000
            with self.reaction_lock(generation, chat):
                reactions = self.begin_reactions(chat, source_id, action,
                    claim=event and result.get('may_execute'), starting=(runtime, epoch))
            with closing(self.library.accounts.connect()) as db, db:
                if verified.get('audio_binding') and verified.get('voice_locale') in ('en','he'):
                    language = verified['voice_locale']
                if not db.execute("UPDATE invocation_delivery SET state='preparing',language=?,audio_binding=?,image_allowed=? WHERE action=? AND state='starting'", (language,verified.get('audio_binding'),image_allowed,action)).rowcount:
                    raise ValueError("Invocation was closed during start")
            source = {field:verified[field] for field in ('owner_name','group_source_length','recent_group_jid','source_text','source_group_name','trigger_kind','source_media_type','target_message','reply_to',
                                                          'owner_reply_scope','generation_stamp') if field in verified}
            from cloud_catalog import requesting_only
            if runtime != key or not requesting_only.get():
                source.update(checkpoint=result['checkpoint'], checkpoint_revision=result['checkpoint_revision'])
            return dict(**source,**result.get('recovery',{}),action=action,epoch=epoch,state='preparing',lease_expires=result['lease']['expires'],ack=None,reactions=reactions,timings=timings,accepted_at_ms=time.time_ns()//1000000)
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
               checkpoint, verify, *, event=None, release=False, steer_guard=None, failed=False, image=None, image_guard=None, send_image=None):
        if not isinstance(text,str) or not text.startswith('🤖') or not text[1:].strip():
            raise ValueError('Expected AI-identified final response')
        timings = {'finish_received_utc_ms': time.time_ns() // 1_000_000}
        import image_finish
        fingerprint = image_finish.fingerprint(text,failed,image)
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
                if image is not None and (ack or send_image is None or image_guard is None or not image_guard(db)
                        or not db.execute('SELECT 1 FROM invocation_delivery WHERE action=? AND image_allowed=1',
                                          (action,)).fetchone()):
                    raise ValueError('Image reply unavailable')
                if steer_guard:
                    steer_guard(db)
                db.execute("UPDATE invocation_delivery SET state='finishing',final_hash=? WHERE action=?",
                           (fingerprint,action))
        reactions = {}
        try:
            if state == 'preparing':
                # Person B's worker requires an explicit quote even for adjacent replies.
                quote = source_id if self.ref == 'person-b' or verified.get('later_message') is not False else None
                emoji = '❌' if failed else '✅'
                reactions[emoji] = mark_reply_ready(self.provider, chat, source_id, emoji=emoji)
                if image is not None:
                    with closing(self.library.accounts.connect()) as db, db:
                        db.execute('BEGIN IMMEDIATE')
                        if not image_guard(db):
                            raise ValueError('Image reply unavailable')
                        receipt = send_image(db,text,image)
                else:
                    receipt = (self.provider.edit(chat,ack,text) if ack else
                               self.provider.send(chat,text,quote))
                timings['final_accepted_utc_ms'] = time.time_ns() // 1_000_000
                with closing(self.library.accounts.connect()) as db, db:
                    db.execute("UPDATE invocation_delivery SET state='confirmed',receipt=? WHERE action=?", (receipt,action))
                from voice_progress import finalize_local
                finalize_local(self.library.accounts,self.provider,generation,chat,source_id,action,event,epoch,token)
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
