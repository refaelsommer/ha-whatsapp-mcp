"""One-use recovery of a specific owner group operation, never of a chat session."""
from contextlib import closing
import json
import re
import secrets

from assignments import RESPONDER, default_responder, effective_owner, require_owner
from automation_schema import tool, validate
from context_repository import awaiting_activation
from group_creation import digest
from invocation_queue import user_stopped, was_emptied
from invocation_timing import INVOCATION_WINDOW_SECONDS
from owner_request_guard import check_origin
from responder_context import caller
from tool_failures import failure, outcome

NAME = 'resume_request'
GUIDE = ('Stop using the old invocation. Only with a saved, unexpired recovery request_id from a '
         'verified pre-dispatch group failure or defer_request, after the fix and confirmed original '
         'finish, call resume_request once with request_id and the complete verified participants in original '
         'order. Never use a message ID, restart cancelled work or repeat uncertain delivery. '
         'Without a recovery ID, reconcile and require a fresh owner command.')
STOP = ('Stop. resume_request requires an unused, unexpired recovery ID and unchanged authorized request. '
        'Do not replay. Reconcile any uncertain outcome before asking for fresh owner input.')


def schema():
    from owner_requests import schema as owner_schema
    return tool(NAME, 'Resume one deferred owner group creation or addition after correcting the fault. '
                'Use the private request_id returned before dispatch and exact verified participants. '
                'No replacement target or old executor token. Check the group receipt. '+GUIDE,
                dict(request_id=dict(type='string',pattern='^[a-f0-9]{64}$'),
                     participants=owner_schema()['inputSchema']['properties']['participants']))


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS request_resumes (
        ticket TEXT PRIMARY KEY, parent TEXT UNIQUE NOT NULL, account TEXT NOT NULL,
        generation TEXT NOT NULL REFERENCES accounts(request_key) ON DELETE CASCADE,
        origin TEXT NOT NULL, mid TEXT NOT NULL, stamp INTEGER NOT NULL, bot TEXT NOT NULL,
        revision INTEGER NOT NULL, target TEXT NOT NULL, evidence TEXT NOT NULL,
        roster TEXT, expires INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0)""")


def fingerprint(owner, source, target):
    return digest([owner,target]+[source.get(k) for k in ('source_text','roster_id','quoted_roster','roster_text')])


def issue(db, adapter, parent, args, stamp, proof, code=None):
    """Called under the original live guard and writer transaction before a job exists."""
    ref, gen, bot = adapter.ref, adapter.generation, caller.get()
    token = secrets.token_hex(32)
    expires = stamp + INVOCATION_WINDOW_SECONDS
    target = {k:args[k] for k in ('alias','group_name','group_jid','name') if k in args}
    revision, = db.execute('SELECT revision FROM assignment_wakes WHERE bot=?',(bot,)).fetchone()
    roster = digest(args['participants']) if code else None
    if not db.execute("""INSERT OR IGNORE INTO request_resumes
        (ticket,parent,account,generation,origin,mid,stamp,bot,revision,target,evidence,roster,expires)
        SELECT ?,?,?,?,?,?,?,?,?,?,?,?,? WHERE ?>unixepoch()
        AND NOT EXISTS (SELECT 1 FROM owner_request_jobs WHERE parent=?)""",
        (digest(token),parent,ref,gen,args['chat_jid'],args['message_id'],stamp,bot,revision,
         json.dumps(target),proof,roster,expires,expires,parent)).rowcount:
        return failure('RESUME_UNAVAILABLE','No new recovery reference was issued.',next_step=STOP,automatic_retry=False)
    fields = dict(request_id=token,resume_until=expires,automatic_retry=False,dispatched=False,next_step=GUIDE)
    if code:
        reason = ('Group wording could not be verified.' if code=='GROUP_TARGET_REQUIRED' else
                  'The linked group worker is unavailable.')
        return failure(code,reason,**fields)
    return outcome(dict(state='deferred',**fields),False)


def unavailable():
    return failure('RESUME_UNAVAILABLE','No eligible recovery for this caller and request.',
                   next_step=STOP,automatic_retry=False)


def resume(service, args):
    from group_creation import request
    from owner_requests import require
    try:
        spec = schema()['inputSchema']
        validate(args,spec,NAME)
        phones = args['participants']
        if (not re.fullmatch('[a-f0-9]{64}',args['request_id']) or len(set(phones))!=len(phones)
                or not all(re.fullmatch(spec['properties']['participants']['items']['pattern'],n) for n in phones)):
            raise ValueError
    except (TypeError,KeyError,ValueError):
        return failure('INVALID_ARGUMENT','Use only request_id and 1–1023 distinct +international participants.',
                       next_step=STOP,automatic_retry=False)
    ticket = digest(args['request_id'])
    bot = caller.get(None)
    try:
        with closing(service.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("""SELECT parent,account,generation,origin,mid,stamp,revision,target,evidence,roster
                FROM request_resumes WHERE ticket=? AND bot=? AND expires>unixepoch() AND used=0""",
                (ticket,bot)).fetchone()
            if not row:
                return unavailable()
            parent,ref,gen,origin,mid,stamp,revision,target,proof,roster = row
            if roster and roster != digest(phones):
                return unavailable()
            fields = json.loads(target)
            operation = 'add_group_members' if 'alias' in fields else 'create_group'
            def guard(conn, jid, op):
                if (bot not in ('dot','grok') or caller.get()!=bot or awaiting_activation(conn)
                        or effective_owner(conn,RESPONDER,default_responder(conn))!=bot
                        or was_emptied(conn,parent) or user_stopped(conn,parent)):
                    raise ValueError
                key = check_origin(service.catalog,conn,ref,gen,origin)
                require_owner(conn,key)
                require(conn,ref,gen,origin,None,False)
                if not conn.execute("""SELECT 1 FROM request_resumes r
                    JOIN assignment_wakes w ON w.bot=r.bot AND w.revision=r.revision
                    JOIN invocation_delivery d ON d.action=r.parent
                    JOIN automation_actions a ON a.key=d.automation AND a.action=d.action
                    JOIN action_executors x ON x.key=a.key AND x.action=a.action AND x.bot=r.bot
                    JOIN dot_automations b ON b.key=?
                    JOIN invocation_sources s ON s.account=r.account AND s.generation=r.generation
                      AND s.chat=r.origin AND s.message_id=r.mid AND s.kind='new' AND unixepoch(s.source_time)=r.stamp
                    WHERE r.ticket=? AND r.expires>unixepoch() AND a.state='complete'
                    AND d.state='confirmed' AND length(d.receipt)>0
                    AND json_extract(b.bindings,'$.'||r.account)=r.generation
                    AND NOT EXISTS(SELECT 1 FROM participant_sources p WHERE p.account=r.account
                        AND p.generation=r.generation AND p.chat=r.origin AND p.message_id=r.mid)
                    AND NOT EXISTS(SELECT 1 FROM invocation_sources n WHERE n.account=r.account
                        AND n.generation=r.generation AND n.chat=r.origin
                        AND (n.rowid>s.rowid OR unixepoch(n.source_time)>r.stamp))
                    AND NOT EXISTS(SELECT 1 FROM invocation_queue q WHERE q.generation=r.generation AND q.chat=r.origin)
                    """,(key,ticket)).fetchone():
                    raise ValueError
            guard(db,None,operation)
            if db.execute('SELECT 1 FROM owner_request_jobs WHERE parent=?',(parent,)).fetchone():
                return unavailable()
            if db.execute('UPDATE request_resumes SET used=1 WHERE ticket=? AND used=0',(ticket,)).rowcount!=1:
                return unavailable()
        adapter = service.adapter(ref,gen,guard)
        original = dict(fields,operation=operation,chat_jid=origin,message_id=mid,participants=phones)
        return request(adapter,parent,original,service.profiles[ref]['signal']['invocation_names'].split(','),
                       recovery=(stamp,proof))
    except Exception:
        return unavailable()
