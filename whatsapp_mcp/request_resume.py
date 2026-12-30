"""One-use recovery of a specific owner group operation, never of a chat session."""
import runtime_config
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
         'Check a saved start ID with resume_request(request_id,status_only=true) before resuming. '
         'Without a recovery ID, reconcile and require a fresh owner command.')
STOP = ('Stop. resume_request requires an unused, unexpired recovery ID and unchanged authorized request. '
        'Do not replay. Reconcile any uncertain outcome before asking for fresh owner input.')


def guidance():
    return GUIDE if runtime_config.GROUP_WRITES_ENABLED else runtime_config.GROUP_STOP


def schema():
    from owner_requests import schema as owner_schema
    spec = tool(NAME, 'Use status_only=true with only request_id to inspect a saved start without consuming it. Resume one deferred owner group creation or addition after correcting the fault. '
                'Use the private request_id returned before dispatch and exact verified participants. '
                'No replacement target or old executor token. Check the group receipt. '+GUIDE,
                dict(request_id=dict(type='string',pattern='^[a-f0-9]{64}$'),
                     status_only=dict(type='boolean'),participants=owner_schema()['inputSchema']['properties']['participants']))

    spec['description'] += (' Only after explicit administrator approval of one legacy failed document addition, '
                            'use event_ref with status_only=true alone to retrieve its private request_id.')
    spec['inputSchema']['properties']['event_ref'] = dict(type='string',pattern='^[a-f0-9]{32}$')
    spec['inputSchema']['required'] = []
    return spec


def install(db):
    db.execute('''CREATE TABLE IF NOT EXISTS request_intake (
        ticket TEXT PRIMARY KEY, parent TEXT UNIQUE NOT NULL,
        generation TEXT NOT NULL REFERENCES accounts(request_key) ON DELETE CASCADE,
        bot TEXT NOT NULL, revision INTEGER NOT NULL, expires INTEGER NOT NULL)''')
    db.execute('CREATE INDEX IF NOT EXISTS intake_expiry ON request_intake(expires)')
    db.execute("""CREATE TABLE IF NOT EXISTS request_resumes (
        ticket TEXT PRIMARY KEY, parent TEXT UNIQUE NOT NULL, account TEXT NOT NULL,
        generation TEXT NOT NULL REFERENCES accounts(request_key) ON DELETE CASCADE,
        origin TEXT NOT NULL, mid TEXT NOT NULL, stamp INTEGER NOT NULL, bot TEXT NOT NULL,
        revision INTEGER NOT NULL, target TEXT NOT NULL, evidence TEXT NOT NULL,
        roster TEXT, expires INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0)""")


def intake(db, parent, generation, executor, stamp):
    """Index the durable queue source at owner acceptance, before any tool work."""
    if not runtime_config.GROUP_WRITES_ENABLED:
        return {}
    bot = caller.get()
    if bot not in ('grok','dot'):
        return {}
    token = digest([NAME,parent,executor])
    expires, revision = db.execute("""SELECT unixepoch(?)+?,revision
        FROM assignment_wakes WHERE bot=?""",(stamp,INVOCATION_WINDOW_SECONDS,bot)).fetchone()
    db.execute('DELETE FROM request_intake WHERE expires<=unixepoch()')
    if not db.execute('INSERT OR IGNORE INTO request_intake VALUES(?,?,?,?,?,?)',
                      (digest(token),parent,generation,bot,revision,expires)).rowcount:
        return {}
    return dict(request_id=token,resume_until=expires,
                recovery_guidance='Keep private. ID alone never allows replay. After a failure use resume_request '
                'with request_id and status_only=true. Only an eligible verified group step can be resumed once.')


def recorded(db, parent, args):
    token = digest([NAME,parent,args['executor_token']])
    row = db.execute("""SELECT 1 FROM request_intake i JOIN assignment_wakes w
        ON w.bot=i.bot AND i.revision=w.revision WHERE i.ticket=? AND i.parent=?
        AND i.bot=? AND i.expires>unixepoch()""",(digest(token),parent,caller.get(None))).fetchone()
    return token if row else None


def fingerprint(owner, source, target):
    return digest([owner,target]+[source.get(k) for k in ('source_text','roster_id','quoted_roster','roster_text')])


def issue(db, adapter, parent, args, stamp, proof, code=None):
    """Called under the original live guard and writer transaction before a job exists."""
    ref, gen, bot = adapter.ref, adapter.generation, caller.get()
    token = recorded(db,parent,args) or secrets.token_hex(32)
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
    if code == 'prepared':
        return fields
    if code:
        reason = ('Group wording could not be verified.' if code=='GROUP_TARGET_REQUIRED' else
                  'The linked group worker is unavailable.')
        return failure(code,reason,**fields)
    return outcome(dict(state='deferred',**fields),False)


def unavailable():
    return failure('RESUME_UNAVAILABLE','No eligible recovery for this caller and request.',
                   next_step=STOP,automatic_retry=False)


def legacy_source(db, ref, event):
    # A confirmed failed owner reply, no previous recovery, no claimed side effect.
    return db.execute("""SELECT s.action,s.account,s.generation,s.chat,s.message_id,unixepoch(s.source_time),
            x.bot,d.receipt,d.final_hash,w.revision
        FROM invocation_event_refs e JOIN dashboard_action_sources s ON e.account=s.account
            AND e.generation=s.generation AND e.chat=s.chat AND e.message_id=s.message_id
            AND s.kind=e.kind AND s.source_time=e.source_time
        JOIN action_executors x ON x.key=s.key AND x.action=s.action
        JOIN assignment_wakes w ON w.bot=x.bot
        JOIN invocation_delivery d ON d.action=s.action AND d.automation=s.key
        JOIN automation_actions a ON a.key=s.key AND a.action=s.action
        WHERE e.ref=? AND e.account=? AND e.kind='new' AND d.state='confirmed'
            AND length(d.receipt)>0 AND a.state='complete'
            AND unixepoch(e.source_time) BETWEEN unixepoch()-? AND unixepoch()
            AND NOT EXISTS (SELECT 1 FROM request_intake WHERE parent=s.action)
            AND NOT EXISTS (SELECT 1 FROM owner_request_jobs WHERE parent=s.action)
            AND NOT EXISTS (SELECT 1 FROM participant_sources WHERE generation=e.generation
                AND chat=e.chat AND message_id=e.message_id)
            AND NOT EXISTS (SELECT 1 FROM invocation_queue WHERE generation=e.generation AND chat=e.chat)
            AND NOT EXISTS (SELECT 1 FROM invocation_sources WHERE generation=e.generation
                AND chat=e.chat AND julianday(source_time)>julianday(e.source_time))""",
        (event,ref,INVOCATION_WINDOW_SECONDS)).fetchone()


def legacy_id(event, row):
    return digest(['approved-document',event,*row])


def approve_document(service, ref, event, title):
    """Admin only. Bind one pre-intake failed document addition, never dispatch."""
    if not runtime_config.GROUP_WRITES_ENABLED:
        return False
    import archive_client
    from chat_registration import blocked_read
    from chat_permissions import account_role
    from owner_requests import require
    from invocation_identity import invocation_action_key
    if not re.fullmatch('[a-f0-9]{32}',event) or not title.strip() or len(title)>100:
        return False
    with closing(service.accounts.connect()) as db, db:
        row = legacy_source(db,ref,event)
        if not row:
            return False
        parent,_,gen,origin,mid,stamp,bot,receipt,final,revision = row
        if parent != invocation_action_key(ref,gen,origin,mid):
            return False
        adapter = service.adapter(ref,gen,None)
        def check():
            check_origin(service.catalog,db,ref,gen,origin)
            require(db,ref,gen,origin,None,False)
            binding = adapter._binding(adapter.alias(origin))
            return (account_role(db,ref,gen)=='write' and adapter._readable(db,binding,origin)
                    and not blocked_read(db,binding,origin,'get_media')
                    and not awaiting_activation(db) and not was_emptied(db,parent) and not user_stopped(db,parent)
                    and effective_owner(db,RESPONDER,default_responder(db))==bot)
        if not check():
            return False
        storage = service.workers.storage
        def read(op, **fields):
            return archive_client.query(storage,ref,dict(operation=op,**fields))
        if read('verify_failed_finish',jid=origin,receipt=receipt,digest=final) is not True:
            return False
        groups = read('resolve',name=title,chat_type='group')
        if len(groups)!=1 or not groups[0].endswith('@g.us'):
            return False
        target = groups[0]
        alias = adapter.alias(target)
        if adapter.target(alias)!=target:
            return False
        owner = archive_client.paired_identity(storage,ref)
        source = read('verify_invocation',kind='new',source_seconds=stamp,jid=origin,message_id=mid,
                      names=service.profiles[ref]['signal']['invocation_names'].split(','),
                      include_source_text=True,plain_group=True,addition_jid=target,addition_title=title)
        if (not owner or not source.get('verified') or source.get('quoted_roster')!='document'
                or not source.get('roster_id') or not source.get('addition_body') or title not in source['source_text']):
            return False
        db.execute('BEGIN IMMEDIATE')
        if legacy_source(db,ref,event)!=row or not check() or adapter._lookup(db,alias)!=target:
            return False
        return bool(db.execute("""INSERT OR IGNORE INTO request_resumes
            (ticket,parent,account,generation,origin,mid,stamp,bot,revision,target,evidence,expires)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (digest(legacy_id(event,row)),parent,ref,gen,origin,mid,stamp,bot,revision,
             json.dumps(dict(alias=alias,group_name=title)),fingerprint(owner,source,target),
             stamp+INVOCATION_WINDOW_SECONDS)).rowcount)


def resume(service, args):
    if not runtime_config.GROUP_WRITES_ENABLED:
        return runtime_config.group_writes_disabled()
    from group_creation import request
    from owner_requests import require
    try:
        spec = schema()['inputSchema']
        validate(args,spec,NAME)
        approved = None
        if 'event_ref' in args:
            if set(args)!={'event_ref','status_only'} or args['status_only'] is not True:
                return unavailable()
            with closing(service.accounts.connect()) as db:
                event = args['event_ref']
                account = db.execute('SELECT account FROM invocation_event_refs WHERE ref=?',(event,)).fetchone()
                row = legacy_source(db,account[0],event) if account else None
                if not row or row[6]!=caller.get(None):
                    return unavailable()
                approved = legacy_id(event,row)
                args = dict(request_id=approved,status_only=True)
        inspecting = args.get('status_only') is True
        if inspecting == ('participants' in args) or ('status_only' in args and not inspecting):
            raise ValueError
        phones = args.get('participants',[])
        if (not re.fullmatch('[a-f0-9]{64}',args['request_id']) or len(set(phones))!=len(phones)
                or not all(re.fullmatch(spec['properties']['participants']['items']['pattern'],n) for n in phones)):
            raise ValueError
    except (TypeError,KeyError,ValueError):
        return failure('INVALID_ARGUMENT','Use request_id with either status_only=true or 1–1023 distinct +international participants.',
                       next_step=STOP,automatic_retry=False)
    ticket = digest(args['request_id'])
    bot = caller.get(None)
    try:
        with closing(service.accounts.connect()) as db, db:
            db.execute('BEGIN' if inspecting else 'BEGIN IMMEDIATE')
            row = db.execute("""SELECT parent,account,generation,origin,mid,stamp,revision,target,evidence,roster
                FROM request_resumes WHERE ticket=? AND bot=? AND expires>unixepoch() AND used=0""",
                (ticket,bot)).fetchone()
            if not row or (inspecting and db.execute(
                    'SELECT 1 FROM invocation_queue WHERE action=?',(row[0],)).fetchone()):
                if inspecting and db.execute('''SELECT 1 FROM request_intake i
                        JOIN assignment_wakes w ON w.bot=i.bot AND w.revision=i.revision
                        WHERE i.ticket=? AND i.bot=? AND i.expires>unixepoch()''',(ticket,bot)).fetchone():
                    return outcome(dict(state='recorded',eligible=False,automatic_retry=False,
                                        next_step='No available verified recovery step. Do not replay.'),False)
                return unavailable()
            parent,ref,gen,origin,mid,stamp,revision,target,proof,roster = row
            if not inspecting and roster and roster != digest(phones):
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
            if inspecting:
                return outcome(dict(state='eligible',eligible=True,automatic_retry=False,dispatched=False,
                                    resume_until=stamp+INVOCATION_WINDOW_SECONDS,
                                    **(dict(request_id=approved) if approved else {}),next_step=GUIDE),False)
            if db.execute('UPDATE request_resumes SET used=1 WHERE ticket=? AND used=0',(ticket,)).rowcount!=1:
                return unavailable()
        adapter = service.adapter(ref,gen,guard)
        original = dict(fields,operation=operation,chat_jid=origin,message_id=mid,participants=phones)
        return request(adapter,parent,original,service.profiles[ref]['signal']['invocation_names'].split(','),
                       recovery=(stamp,proof))
    except Exception:
        return unavailable()
