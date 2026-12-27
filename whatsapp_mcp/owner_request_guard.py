"""Revalidate the originating owner invocation in each request transaction."""
import re

from accounts import account_is_current
from assignments import RESPONDER, default_responder, effective_owner, require_owner
from automation_schema import MAX_STORED_COUNTER, validate
from chat_alias import alias_for_chat
from chat_permissions import standing_grant
from cloud_catalog import all_chats_binding, cross_account_call
from context_repository import awaiting_activation
from invocation_identity import invocation_action_key, require_active_owner
from invocation_provider import MESSAGE_ID
from invocation_queue import user_stopped, was_emptied
from invocation_timing import INVOCATION_WINDOW_SECONDS
from legacy_permissions import blocked
from responder_context import caller
from worker_policy import invocation_routes


def check_origin(catalog, db, ref, generation, origin):
    """Check the source independently of the destination, including when a schedule fires."""
    if (cross_account_call.get() or all_chats_binding.get() is not None
            or not generation or catalog.local_generations.get(ref) != generation
            or ref not in catalog.invocation_providers or not account_is_current(db,ref,generation)
            or blocked(db,ref,generation,'message_context','chat_jid',origin)
            or blocked(db,ref,generation,'send_message','recipient',origin)):
        raise ValueError('Current owner source route required')
    paired = getattr(catalog,'paired_phones',{})
    profile = catalog.owner_requests.profiles.get(ref)
    if not profile or not profile.get('invocation_source_events'):
        raise ValueError('Owner invocation route unavailable')
    routes = invocation_routes(profile)
    responders = {route.get('automation') for route in routes.values()}
    if len(responders) != 1 or None in responders:
        raise ValueError('Unique owner responder required')
    key, = responders
    if ref in paired:
        owner = paired[ref]
        if (not owner or key != 'owner-phone-' + ref or owner not in routes
                or not db.execute("""SELECT 1 FROM owner_auto_phones
                    WHERE target=? AND generation=? AND jid=?""",(ref,generation,owner)).fetchone()):
            raise ValueError('Current owner enrollment required')
        if origin == owner:
            return key
    elif origin in routes:
        return key

    # Do not rely on the worker's cached grant. The live grant also governs a
    # scheduled job after its dynamic route is displaced from the warm set.
    binding = (ref,generation,alias_for_chat(profile['token'],ref,generation,origin))
    if (not db.execute("""SELECT 1 FROM named_aliases WHERE account=? AND generation=?
                          AND alias=? AND jid=?""",(*binding,origin)).fetchone()
            or not standing_grant(db,binding,write=True)):
        raise ValueError('Current source Write required')
    return key


def make_guard(catalog, ref, generation, args):
    """Return a read-only fence check. Never renew, claim or switch the caller."""
    from scoped_invocation import COMMON
    validate(args, dict(type='object', properties=COMMON, required=list(COMMON),
                        additionalProperties=False), 'owner_request')
    args = args.copy()
    chat, mid = args['chat_jid'], args['message_id']
    if (not MESSAGE_ID.fullmatch(mid) or not 0 < args['epoch'] <= MAX_STORED_COUNTER
            or not re.fullmatch('[A-Za-z0-9_-]{32,128}',args['executor_token'])):
        raise ValueError('Invalid owner request fence')

    def verify(db):
        bot = caller.get(None)
        if (awaiting_activation(db) or bot not in ('dot','grok')
                or bot != effective_owner(db,RESPONDER,default_responder(db))):
            raise ValueError('Current assigned owner responder required')
        key = check_origin(catalog,db,ref,generation,chat)
        require_owner(db,key)
        action = require_active_owner(db,ref,generation,key,args)
        if was_emptied(db,action) or user_stopped(db,action):
            raise ValueError('Invocation closed')
        # Tie the original authenticated bot, action and exact source version
        # together. An edit or reaction supersedes an earlier source fence.
        event = db.execute("""SELECT e.kind,e.source_time FROM invocation_queue q
            JOIN invocation_delivery d ON d.action=q.action
            JOIN automation_actions a ON a.key=d.automation AND a.action=d.action
            JOIN action_executors x ON x.key=a.key AND x.action=a.action
            JOIN invocation_event_refs e ON e.ref=q.event_ref AND e.account=q.account
                AND e.generation=q.generation AND e.chat=q.chat
            JOIN dot_automations b ON b.key=q.responder
            WHERE q.action=? AND q.responder=? AND q.account=? AND q.generation=?
                AND q.chat=? AND e.message_id=? AND q.deadline>unixepoch()
                AND a.state='reserved' AND x.bot=?
                AND json_extract(b.bindings,'$.'||q.account)=q.generation
                AND NOT EXISTS(SELECT 1 FROM invocation_outbox WHERE action=q.action)""",
            (action,key,ref,generation,chat,mid,bot)).fetchone()
        latest = db.execute("""SELECT kind,source_time FROM invocation_sources
            WHERE account=? AND generation=? AND chat=? AND message_id=?
                AND observed BETWEEN unixepoch()-? AND unixepoch()
                AND unixepoch(source_time) BETWEEN unixepoch()-? AND unixepoch()
            ORDER BY julianday(source_time) DESC,kind ASC,rowid DESC LIMIT 1""",
            (ref,generation,chat,mid,INVOCATION_WINDOW_SECONDS,INVOCATION_WINDOW_SECONDS)).fetchone()
        if (not event or event != latest or event[0] not in ('new','edit','reaction')
                or action != invocation_action_key(ref,generation,chat,mid,event)):
            raise ValueError('Current reserved owner request required')
        return action
    return verify
