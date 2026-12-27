"""Publish a generation-bound routing directory; never send it over a wake transport."""
from contextlib import closing
from hashlib import sha256
import json
import re

from chat_permissions import account_role

# Labels and invocation names are display values, never credentials or routing authority.
JID = re.compile(r'\S+@(?:s\.whatsapp\.net|g\.us|lid|broadcast|newsletter)\b', re.I)
INVOCATION_TOOLS = frozenset(('invocation_start', 'invocation_finish'))


def install(db):
    db.execute('CREATE TABLE IF NOT EXISTS assignment_notice_skip(bot TEXT PRIMARY KEY,revision INTEGER NOT NULL)')
    db.execute("""CREATE TABLE IF NOT EXISTS assignment_accounts(
        ref TEXT PRIMARY KEY, stamp TEXT NOT NULL, metadata TEXT)""")


def stamp(ref, generation):
    return sha256(json.dumps(['routing-v1', ref, generation]).encode()).hexdigest()


def _metadata(db, services, catalog, ref, generation, name):
    """Restrict the directory to the same current native bindings as list_accounts."""
    if catalog.local_generations.get(ref) != generation or ref not in catalog.endpoints:
        return None
    profile = services.profiles.get(ref, {})
    signal = profile.get('signal', {})
    tools = catalog.endpoints[ref].allowed_tools
    responders = sorted({r['automation'] for r in profile.get('invocation_routes', {}).values()})
    names = [v.strip() for v in signal.get('invocation_names', '').split(',')
             if v.strip() and not JID.search(v)]
    data = dict(account_ref=ref, display_name=JID.sub('[private]',name),
                tool_prefix=catalog.name(ref,''), generation_stamp=stamp(ref,generation),
                signal_label=signal.get('label'), invocation_names=names,
                invocation_reactions=sorted(services.workers.trigger_snapshots.get(ref,{})),
                responder_keys=responders, tools=sorted(tools),
                invocation_configured=bool(names and responders and ref in services.workers.source_handlers
                                           and INVOCATION_TOOLS <= tools),
                scope='self_only' if responders == ['owner-phone-'+ref] else 'approved_routes',
                account_role=account_role(db,ref,generation))
    if ref in getattr(catalog,'paired_phones',{}):
        data['stable_tool_prefix'] = 'paired_phone__'
        # The base enrollment and its history ceiling stay separate from live Write.
        data['owner_reply_policy'] = 'self_or_verified_write'
    return json.dumps(data,sort_keys=True,ensure_ascii=False)


def _registered(db):
    return db.execute("""SELECT ref,request_key,name FROM accounts
        WHERE ref NOT IN (SELECT ref FROM deleting) ORDER BY ref""").fetchall()


def refresh(services, catalog):
    """Probe workers outside the write transaction; ignore stale samples during rotation."""
    from assignments import RESPONDER, changed, default_responder, effective_owner
    accounts = services.accounts
    with closing(accounts.connect()) as db:
        before = _registered(db)
        workers = {ref:services.workers.running.get(ref) for ref,_,_ in before}
        health = services.worker_sessions.health_by_account(workers)
        with db:
            db.execute('BEGIN IMMEDIATE')
            if before != _registered(db):
                return
            previous = {ref:(key,data) for ref,key,data in db.execute(
                'SELECT ref,stamp,metadata FROM assignment_accounts')}
            current = {}
            for ref,generation,name in before:
                key = stamp(ref,generation)
                state = health[ref]
                if state == 'Logged in' and workers[ref] is not None and workers[ref] is services.workers.running.get(ref):
                    current[ref] = key,_metadata(db,services,catalog,ref,generation,name)
                elif state not in ('Signed out','Awaiting QR scan') and previous.get(ref,(None,))[0] == key:
                    # A transient worker restart is not an account removal.
                    current[ref] = previous[ref]
            if previous == current:
                return
            db.execute('DELETE FROM assignment_accounts')
            db.executemany('INSERT INTO assignment_accounts VALUES(?,?,?)',
                           [(ref,*entry) for ref,entry in current.items()])
            changed(db, effective_owner(db,RESPONDER,default_responder(db)))


def read(db, routes):
    """A complete replacement for the recipient's previous routing directory."""
    entries = []
    setup = 0
    for ref, generation, key, metadata in db.execute("""SELECT a.ref,a.request_key,i.stamp,i.metadata
            FROM assignment_accounts i JOIN accounts a USING(ref)
            WHERE a.ref NOT IN (SELECT ref FROM deleting) ORDER BY a.ref"""):
        if stamp(ref,generation) != key:
            continue
        if metadata is None:
            # A dashboard-only account has no cloud grant. Never publish its identity.
            setup += 1
        elif ref in routes:
            entries.append(json.loads(metadata))
    return dict(accounts=entries,unrouted_account_count=setup)


def route_check_schema():
    from automation_schema import tool
    check = tool('paired_phone__route_check',
        'Check the paired SELF route locally using automation_list({}).assignment_snapshot revision and paired entry. Optional include_owner_request_permissions=true returns current owner_request_permissions {cross_chat,schedule,image_reply}, all default off. Read only, no WhatsApp request, lease or delivery. Change only in Home Assistant → WhatsApp MCP → WhatsApp accounts → View account → Chat permissions → Owner requests. Use fresh accepted start for actual work.',
        dict(account_ref=dict(type='string',pattern='^person-[a-j]$'),
             generation_stamp=dict(type='string',pattern='^[0-9a-f]{64}$'),
             assignment_revision=dict(type='integer',minimum=0)))
    check['inputSchema']['properties']['include_owner_request_permissions'] = dict(type='boolean', default=False)
    check['annotations'] = {'readOnlyHint':True}
    return check


def paired_tools(*, enrollment=False, triggers=False):
    """A stable schema for connectors that cache the catalog before enrollment."""
    from scoped_invocation import COMMON, TOOLS, STATUS_TOOL
    import paired_audio
    from copy import deepcopy
    yield route_check_schema()
    templates = [*TOOLS, STATUS_TOOL, paired_audio.schema(COMMON), paired_audio.direct_schema(COMMON), paired_audio.progress_schema(COMMON)]
    if triggers:
        import trigger_policy
        templates.append(trigger_policy.schema(COMMON))
    if enrollment:
        from owner_pairing import schema
        templates.append(schema(COMMON, automatic=True))
    for template in templates:
        entry = deepcopy(template)
        if entry['name']=='invocation_start':
            entry['description'] += (' chat_alias identifies the chat only. For a requested generated PNG '
                                     'use paired_phone__invocation_finish image_png_base64 only if image_reply_allowed=true.')
        if entry['name']=='invocation_finish':
            from image_finish import extend
            extend(entry)
        entry['name'] = 'paired_phone__'+entry['name']
        purpose = ('For enrolled owner replies only. A fresh accepted event_ref start returns '
                   'owner_reply_scope self or approved_chat. Reply only to that exact chat. '
                   if template['name'] in INVOCATION_TOOLS or template['name'] in ('invocation_finish_status', paired_audio.TOOL, paired_audio.DIRECT_TOOL, paired_audio.PROGRESS_TOOL)
                   else 'For an automatically enrolled SELF route only. ')
        entry['description'] = (purpose + 'Use account_ref and generation_stamp '
                                'from the current assignment snapshot. '+entry['description'])
        schema = entry['inputSchema']
        schema['properties'].update(account_ref=dict(type='string',pattern='^person-[a-j]$'),
                                    generation_stamp=dict(type='string',pattern='^[0-9a-f]{64}$'))
        schema['required'].extend(('account_ref','generation_stamp'))
        yield entry


def dispatch_paired(catalog, name, arguments):
    from assignments import default_responder, effective_owner, RESPONDER
    from responder_context import caller
    if not isinstance(arguments,dict):
        raise ValueError('Invalid phone invocation')
    args = arguments.copy()
    ref = args.pop('account_ref',None)
    expected = args.pop('generation_stamp',None)
    op = name.removeprefix('paired_phone__')
    if op=='route_check':
        from automation_schema import validate
        validate(arguments,route_check_schema()['inputSchema'],name)
    elif ((op=='pair_owner_phone' and getattr(catalog,'paired_enrollment',False)) or
          (op=='manage_invocation_trigger' and getattr(catalog,'trigger_edits',False))):
        if not isinstance(ref,str) or not isinstance(args.get('chat_jid'),str) or args['chat_jid']!=catalog.paired_phones.get(ref):
            raise ValueError('Paired owner SELF required')
    elif not isinstance(ref,str) or op not in (*INVOCATION_TOOLS,'invocation_finish_status','transcribe_message','get_invocation_audio','invocation_audio_progress'):
        raise ValueError('Unsupported phone route')
    with closing(catalog.accounts.connect()) as db:
        db.execute('BEGIN')
        if caller.get()!=effective_owner(db,RESPONDER,default_responder(db)):
            raise ValueError('Standby responder')
        generation = catalog.local_generations.get(ref)
        if (ref not in catalog.paired_phones or not generation or expected!=stamp(ref,generation)
                or not db.execute("""SELECT 1 FROM accounts a JOIN owner_auto_phones p
                    ON a.ref=p.target AND a.request_key=p.generation WHERE a.ref=? AND p.generation=?
                    AND a.ref NOT IN (SELECT ref FROM deleting)""",(ref,generation)).fetchone()):
            raise ValueError('Refresh the account directory')
        if op=='route_check':
            revision = db.execute('SELECT revision FROM assignment_wakes WHERE bot=?',
                                  (caller.get(),)).fetchone()
            if revision!=(args['assignment_revision'],):
                raise ValueError('Refresh the account directory')
            metadata = db.execute('SELECT metadata FROM assignment_accounts WHERE ref=? AND stamp=?',
                                  (ref,expected)).fetchone()
            info = json.loads(metadata[0]) if metadata and metadata[0] else {}
            endpoint = catalog.endpoints.get(ref)
            required = INVOCATION_TOOLS | {'invocation_finish_status'}
            if (not endpoint or info.get('scope')!='self_only'
                    or info.get('stable_tool_prefix')!='paired_phone__'
                    or info.get('generation_stamp')!=expected or info.get('account_ref')!=ref
                    or info.get('responder_keys')!=['owner-phone-'+ref]
                    or not info.get('invocation_configured')
                    or not required.issubset(info.get('tools',[]))
                    or not required.issubset(endpoint.allowed_tools)
                    or any(catalog.routes.get(catalog.name(ref,key))!=(endpoint,key) for key in required)):
                raise ValueError('Paired phone route not registered')
            result = dict(arguments,scope='self_only',status='registered')
            if result.pop('include_owner_request_permissions', False):
                from owner_requests import settings
                result['owner_request_permissions'] = settings(db, ref, generation)
            return dict(structuredContent=result,content=[dict(type='text',text=json.dumps(result))])
    if op in ('pair_owner_phone','manage_invocation_trigger','transcribe_message','get_invocation_audio','invocation_audio_progress'):
        # Only the stable dispatcher can reach this private invocation-bound
        # handler. There is no per-slot public pairing or media operation.
        endpoint = catalog.endpoints.get(ref)
        if not endpoint or endpoint.ref!=ref:
            raise ValueError('Paired phone route not registered')
        return endpoint.call_tool(op,args)
    if op == 'invocation_finish' and ('failed' in args or 'image_png_base64' in args):
        from image_finish import current_binding
        marker = current_binding.set((ref,generation))
        try:
            return catalog.call_tool(catalog.name(ref,op),args)
        finally:
            current_binding.reset(marker)
    return catalog.call_tool(catalog.name(ref,op),args)
