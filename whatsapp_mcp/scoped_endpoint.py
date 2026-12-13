"""Assemble a shared catalog from explicitly permitted account routes."""
from accounts import SLOTS
from cloud_catalog import AccountEndpoint
from runtime_config import worker_port
from scoped_client import NativeScopedClient, ScopedClient


def configured_catalog(routes, profiles=None, approvals=None, library=None, signal_lists=None, source_handlers=None, workers=None):
    from cloud_catalog import CloudCatalog
    if not isinstance(routes, list) or not 1 <= len(routes) <= len(SLOTS):
        raise ValueError('Expected one to ten scoped routes')
    endpoints = []
    providers = {}
    addresses = set()
    tokens = set()
    for route in routes:
        if not isinstance(route, dict) or set(route) not in (
                {'ref','url','token','ca_pem','tools'}, {'ref','tools'}):
            raise ValueError('Invalid scoped route')
        permitted = route['tools']
        if not isinstance(permitted, list) or not permitted or not all(isinstance(t,str) for t in permitted):
            raise ValueError('Explicit tool grants required')
        if {'edit_transfer_notice', 'set_invocation_reaction'}.intersection(permitted):
            raise ValueError('Internal job-bound operation cannot be published')
        if 'url' in route:
            client = ScopedClient(route['url'], route['token'], route['ca_pem'])
            address = client.host, client.port
        else:
            ref = route['ref']
            if ref not in SLOTS or ref not in (profiles or {}):
                raise ValueError('Native route requires an account policy')
            client = NativeScopedClient(ref, profiles[ref]['token'])
            address = '127.0.0.1', worker_port(ref)
        if address in addresses or client.token in tokens:
            raise ValueError('Overlapping account bindings')
        addresses.add(address)
        tokens.add(client.token)
        endpoint = client.endpoint(route['ref'], permitted)
        if approvals is not None and 'url' not in route:
            from legacy_permissions import guard
            bindings = getattr(approvals,'write_bindings',{}).get(endpoint.ref,{})
            def guarded(name,args,e=endpoint,bindings=bindings):
                if name in ('message_context','group_info','send_message','typing','check_text_send','set_invocation_reaction'):
                    field = {'send_message':'recipient','check_text_send':'canonical_jid'}.get(name,'chat_jid')
                    target = args.get(field)
                    if isinstance(target,str) and target in bindings:
                        from chat_permissions import account_role, state
                        from contextlib import closing
                        with closing(approvals.accounts.connect()) as db:
                            binding = bindings[target]
                            if (approvals.accounts.generation(e.ref)!=binding[1] or e.ref in approvals.accounts.deleting()
                                    or (account_role(db,*binding[:2])!='write' and state(db,binding,'write')!='approved')):
                                raise ValueError('Shared Write permission required')
                if name == 'check_text_send':
                    guard(approvals.accounts,e.ref,'send_message',{'recipient':args.get('canonical_jid')})
                guard(approvals.accounts,e.ref,name,args)
                return e.call_tool(name,args)
            endpoint = AccountEndpoint(endpoint.ref,endpoint.allowed_tools,endpoint.list_tools,guarded)
        if 'approve_invoked_chat' in permitted:
            if approvals is None or 'url' in route:
                raise ValueError('Invoked approvals require an account-local worker')
            tool = {'name': 'approve_invoked_chat',
                    'description': 'Record an owner-authorized invocation chat for bounded reads and text replies. Applies at worker startup.',
                    'inputSchema': {'type': 'object', 'additionalProperties': False,
                                    'required': ['alias', 'approval_ref'], 'properties': {
                                        'alias': {'type': 'string', 'pattern': '^AUTO_[0-9A-F]{24}$'},
                                        'approval_ref': {'type': 'string'}}}}
            upstream = endpoint
            endpoint = AccountEndpoint(upstream.ref, upstream.allowed_tools,
                lambda e=upstream, tool=tool: [*e.list_tools(), tool],
                lambda name, args, e=upstream: approvals.activate(e.ref, args)
                    if name == 'approve_invoked_chat' else e.call_tool(name, args))
        if 'drive_report_upload' in permitted:
            if approvals is None or 'url' in route:
                raise ValueError('Upload reporting requires a native account')
            from upload_progress import UploadProgress
            endpoint = UploadProgress(approvals.accounts).bind(endpoint)
        if 'drive_begin_with_progress' in permitted:
            if approvals is None or 'url' in route:
                raise ValueError('Progress notices require a native account')
            from scoped_progress import bind as bind_progress
            endpoint = bind_progress(endpoint, approvals.accounts, profiles[endpoint.ref].get('notice_edit_key'),
                                     profiles[endpoint.ref].get('notice_fixture'))
        if {'resolve_chat_by_name', 'list_chats', 'search_contacts'}.intersection(permitted):
            if approvals is None or 'url' in route:
                raise ValueError('Named lookup requires an account-local archive')
            from named_chats import bind
            endpoint = bind(endpoint, approvals.profile(endpoint.ref) if getattr(approvals,"write_bindings",{}).get(endpoint.ref) else profiles[endpoint.ref], approvals, workers)
        if {'invocation_start', 'invocation_finish', 'account_permissions', 'manage_invocation_permission'}.intersection(permitted):
            if library is None or approvals is None or 'url' in route:
                raise ValueError('Invocation tools require native worker and automation library')
            from scoped_invocation import bind as bind_invocation
            endpoint = bind_invocation(endpoint, approvals.profile(endpoint.ref), approvals, library, source_handlers, providers, signal_lists)
        if 'list_invocation_names' in permitted:
            if signal_lists is None or 'url' in route:
                raise ValueError('Invocation name discovery requires a native account')
            endpoint = signal_lists.bind_discovery(endpoint, profiles[endpoint.ref].get('signal'))
        if 'url' not in route and approvals is not None:
            import drive_admin
            if drive_admin.REQUIRED <= endpoint.allowed_tools:
                endpoint = drive_admin.bind(endpoint, approvals.accounts)
        pairing = getattr(approvals, 'pairing', None)
        if pairing and endpoint.ref in getattr(pairing,'managed',{}):
            # Keep native SELF primitives private to the fenced invocation provider.
            from owner_phone_policy import PUBLIC
            from scoped_invocation import TOOLS, STATUS_TOOL
            endpoint = AccountEndpoint(endpoint.ref, PUBLIC,
                lambda: [*TOOLS, STATUS_TOOL], endpoint.call_tool)
        if pairing and endpoint.ref == pairing.target and not approvals.accounts.generation(endpoint.ref):
            # Discovery must not contact an unpaired worker or expose archive tools.
            from scoped_invocation import TOOLS, STATUS_TOOL
            def unavailable(name, args):
                raise ValueError('Phone is not linked')
            endpoints.append(AccountEndpoint(endpoint.ref,
                frozenset(item['name'] for item in [*TOOLS, STATUS_TOOL]),
                lambda: [*TOOLS, STATUS_TOOL], unavailable))
        else:
            endpoints.append(endpoint)
    catalog = CloudCatalog(endpoints, approvals.accounts if approvals else None,
                        [r['ref'] for r in routes if 'url' not in r])
    catalog.trigger_edits = signal_lists is not None
    catalog.invocation_providers = providers
    catalog.self_only_routes = {ref for ref in providers
        if {route['automation'] for route in profiles[ref].get('invocation_routes', {}).values()}
        == {'owner-phone-' + ref}}
    return catalog
