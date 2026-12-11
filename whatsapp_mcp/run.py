"""Start the single HA app's local account manager and ingress UI."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import logging
import signal
import time
from threading import Event, Thread

from invoked_approval import InvokedApprovals
from accounts import Accounts
from automation_library import AutomationLibrary
from cloud_listener import CloudServer
from scoped_endpoint import configured_catalog
from dashboard import Dashboard
from signal_lists import SignalLists
from workers import Workers
from worker_policy import parse_profiles
from tunnel import Tunnel


def refresh_write_routes(accounts, workers, routes, profiles, catalog, library, lists):
    from chat_permissions import invocation_write_bindings
    for route in routes:
        ref = route['ref']
        if 'url' in route or ref not in profiles:
            continue
        bindings = invocation_write_bindings(accounts, ref, profiles[ref])
        with workers.lock:
            previous = workers.approvals.write_bindings.get(ref, {})
            if bindings == previous:
                continue
            workers.stop_for_policy_reload(ref)
            workers.approvals.write_bindings[ref] = bindings
            try:
                rebuilt = configured_catalog([route], profiles, workers.approvals, library,
                                             lists, workers.source_handlers, workers)
            except Exception:
                workers.approvals.write_bindings[ref] = previous
                raise
            catalog.endpoints[ref] = rebuilt.endpoints[ref]
            catalog.routes.update(rebuilt.routes)
            catalog.invocation_providers.update(rebuilt.invocation_providers)
            from contextlib import closing
            with closing(accounts.connect()) as db, db:
                for chat in bindings.keys()-previous.keys():
                    db.execute('UPDATE invocation_queue SET next_wake=0 WHERE account=? AND generation=? AND chat=?',
                               (ref,accounts.generation(ref),chat))


def main():
    root = Path('/data')
    os.umask(0o077)
    storage = root / 'workers'
    storage.mkdir(exist_ok=True)
    # Workers may traverse this parent, but only their own directory is readable.
    storage.chmod(0o711)
    options_file = root / 'options.json'
    if options_file.exists():
        options_file.chmod(0o600)
    options = json.loads(options_file.read_text()) if options_file.exists() else {}
    accounts = Accounts(root / 'registry', reserve_legacy=options.get('reserve_existing_accounts') is True)
    try:
        profiles = parse_profiles(options.get('worker_cloud_policies', '{}'))
    except (ValueError, TypeError, RecursionError):
        raise SystemExit('Invalid private worker cloud policies') from None
    lists = SignalLists(accounts, profiles)
    for ref in lists.base:
        profiles[ref]['signal'] = lists.signal(ref)
    workers = Workers(accounts, storage, profiles=profiles)
    workers.signal_lists = lists
    workers.approvals = InvokedApprovals(accounts, root, profiles,
        json.loads(options.get('invocation_approval_records', '{}')))
    stop = Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    server = Dashboard(('0.0.0.0', 8100), accounts, workers)
    from chat_permissions import initialize, invocation_write_bindings
    initialize(accounts)
    workers.approvals.write_bindings = {ref: invocation_write_bindings(accounts,ref,profile)
                                       for ref,profile in profiles.items()}
    server.signal_lists = lists
    progress_threads = []
    cloud = None
    tunnel = None
    if options.get("shared_tunnel_enabled") and not options.get("shared_cloud_enabled"):
        raise SystemExit("The shared tunnel requires the scoped listener")
    if options.get('shared_cloud_enabled') is True:
        try:
            routes = json.loads(options['shared_cloud_routes'])
            library = None
            if options.get('automation_library_enabled') is True:
                library = AutomationLibrary(accounts, [route['ref'] for route in routes],
                    calendar_policy=json.loads(options.get('scheduled_calendar_actions', '{}')),
                    post_policy=json.loads(options.get('scheduled_post_changes', '{}')))
            catalog = configured_catalog(routes, profiles, workers.approvals, library, lists, workers.source_handlers, workers)
            workers.member_providers = catalog.invocation_providers
            if library:
                from invocation_outbox import consume
                for ref in catalog.endpoints:
                    if ref in profiles and catalog.name(ref,'invocation_finish_status') in catalog.routes:
                        consumer = Thread(target=consume,args=(accounts,catalog,ref,profiles[ref]['token'],stop),daemon=True)
                        consumer.start()
                        progress_threads.append(consumer)
                from assignments import notify
                monitor = Thread(target=notify,args=(accounts,profiles,stop),daemon=True)
                monitor.start()
                progress_threads.append(monitor)
            server.library = catalog.library = library
            workers.bound_routes = set(catalog.endpoints)
            workers.reaction_observers = {route['ref'] for route in routes if 'url' not in route
                and {'list_messages', 'resolve_chat_by_name'} <= set(route['tools'])}
            server.approval_routes = {ref for ref, endpoint in catalog.endpoints.items()
                                      if 'approve_invoked_chat' in endpoint.allowed_tools}
            if options.get('shared_tunnel_enabled') is True:
                tunnel = Tunnel(options)
            server.catalog = catalog
            cloud = CloudServer(18120, options['shared_cloud_token'], catalog,
                                json.loads(options.get('requester_credentials','{}')))
        except (KeyError, TypeError, ValueError, OSError):
            server.server_close()
            raise SystemExit('Invalid private shared cloud configuration') from None
        from member_responder import bind_member_credentials
        from functools import partial
        from member_picker import archive
        from member_review import MemberReview
        review_config = json.loads(options.get('member_policy_review','{}'))
        review_answer = MemberReview(review_config) if review_config else None
        member_credentials = json.loads(options.get('member_responder_credentials','{}'))
        forbidden = {options.get('codex_cloud_token'),options.get('grok_discovery_token'),
                     *(profile.get('token') for profile in profiles.values())}
        verifier_hashes = [p.read_text().strip() for p in (root/'grok-runtime.sha256',root/'grok-self-trial.sha256')
                           if p.exists()]
        bind_member_credentials(cloud,accounts,member_credentials,partial(archive,server),review_answer,
                                forbidden=forbidden,verifier_hashes=verifier_hashes)
        from member_wakes import configure as configure_member_wakes, publish as publish_member_wakes
        personal_hooks = [p.get('signal',{}).get('webhook') for p in profiles.values()]
        member_wakes = configure_member_wakes(json.loads(options.get('member_wake_routes','{}')),
                                              member_credentials,personal_hooks)
        shared_members = {bot: {ref: profile.get('signal',{})
                                for ref,profile in profiles.items()} for bot in member_credentials}
        hosted = None
        dedicated_grok = 'grok' in member_credentials or (options.get('member_xai_key') and options.get('member_xai_model'))
        if (root/'grok-runtime.sha256').exists() and (options.get('member_grok_webhook_grant') or not dedicated_grok):
            from member_wakes import start_dashboard_routing
            start_dashboard_routing(accounts,options.get('member_grok_webhook_grant'),options.get('member_grok_webhook_event'))
            from member_responder import MemberResponder
            # In hosted mode the bot judges answer scope; HA still fences source and destination.
            hosted = MemberResponder(accounts,'grok',catalog,partial(archive,server),lambda policy,source,text: True)
            shared_members['grok'] = {}
        local_grok = None
        if not hosted and options.get('member_xai_key') and options.get('member_xai_model'):
            from member_grok import GrokMember
            from member_responder import MemberResponder
            model = GrokMember(options['member_xai_key'],options['member_xai_model'])
            executor = MemberResponder(accounts,'grok',catalog,partial(archive,server),model.review)
            local_grok = partial(model.run,executor)
        server.member_wake_bots = frozenset(shared_members) | ({'grok'} if local_grok else set())
        server.member_review_configured = review_answer is not None or local_grok is not None or hosted is not None
        if shared_members or local_grok:
            monitor = Thread(target=publish_member_wakes,args=(accounts,member_wakes,stop,shared_members,local_grok,hosted),daemon=True)
            monitor.start()
            progress_threads.append(monitor)
        Thread(target=cloud.serve_forever, daemon=True).start()
        from scoped_progress import BEGIN, SYNC, poll_notices
        for endpoint in catalog.endpoints.values():
            if {BEGIN, SYNC} <= endpoint.allowed_tools:
                monitor = Thread(target=poll_notices, args=(accounts, endpoint, stop), daemon=True)
                monitor.start()
                progress_threads.append(monitor)
    codex_cloud = codex_tunnel = None
    if options.get('codex_send_grants'):
        from codex_sends import CodexSends
        token = options['codex_cloud_token']
        requester_tokens = [b['token'] for b in json.loads(options.get('requester_credentials','{}')).values()]
        if token in [options.get('shared_cloud_token'), *requester_tokens]:
            raise ValueError('Codex requires a separate credential')
        grants = json.loads(options['codex_send_grants'])
        if options.get('codex_tunnel_id') or options.get('codex_tunnel_runtime_key'):
            if options.get('codex_tunnel_id') == options.get('shared_tunnel_id'):
                raise ValueError('Codex requires a separate tunnel identity')
            codex_tunnel = Tunnel(dict(shared_cloud_token=token, shared_tunnel_id=options['codex_tunnel_id'],
                                       shared_tunnel_runtime_key=options['codex_tunnel_runtime_key']), port=18121)
        codex_cloud = CloudServer(18121, token, CodexSends(workers, grants))
        Thread(target=codex_cloud.serve_forever, daemon=True).start()
    discovery = None
    discovery_key = options.get('grok_discovery_token')
    if discovery_key:
        from cloud_catalog import DiscoveryCatalog
        if not cloud or not catalog.library:
            raise ValueError('Grok discovery requires the shared catalog and library')
        if (('Bearer '+discovery_key).encode() in cloud.principals
                or discovery_key == options.get('codex_cloud_token')
                or any(discovery_key == profile.get('token') for profile in profiles.values())):
            raise ValueError('Grok discovery requires an independent credential')
        from worker_policy import invocation_routes
        responders = {ref:{rules['automation'] for rules in invocation_routes(workers.approvals.profile(ref)).values()}
                      for ref in workers.source_handlers}
        discovery = CloudServer(18122, discovery_key, DiscoveryCatalog(catalog, responders), host='0.0.0.0')
        verifier = root / 'grok-self-trial.sha256'
        runtime_verifier = root / 'grok-runtime.sha256'
        if runtime_verifier.exists():
            from grok_trial import GrokRuntime
            server.grok_runtime_configured = True
            discovery.extra_principal = (runtime_verifier.read_text().strip(), GrokRuntime(catalog,hosted))
        elif verifier.exists():
            from grok_trial import GrokTrial, KEY
            from worker_policy import invocation_routes
            profile = workers.approvals.profile('person-a')
            import subprocess
            import sys
            identity = subprocess.run([sys.executable,'-I',str(Path(__file__).with_name('worker_entry.py').resolve()),'--paired-self'],
                                      cwd=storage/'person-a',user=63000,group=63000,extra_groups=[],
                                      capture_output=True,text=True,timeout=8)
            chat = identity.stdout.strip() if identity.returncode == 0 else None
            if chat and invocation_routes(profile).get(chat,{}).get('automation') == KEY:
                discovery.extra_principal = (verifier.read_text().strip(), GrokTrial(catalog, chat, accounts.generation('person-a')))
        if 'grok' in member_credentials:
            bearer = ('Bearer '+member_credentials['grok']).encode()
            discovery.principals[bearer] = cloud.principals[bearer]
        Thread(target=discovery.serve_forever, daemon=True).start()
    from drive_admin import listen
    Thread(target=listen, daemon=True).start()
    server.tunnel = tunnel
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        next_policy_check = time.monotonic() + 5
        while not stop.is_set():
            if cloud and time.monotonic() >= next_policy_check:
                try:
                    for ref in workers.reaction_observers:
                        workers.refresh_reaction_scope(ref)
                    refresh_write_routes(accounts, workers, routes, profiles, catalog, library, lists)
                except (OSError, sqlite3.Error, ValueError, subprocess.TimeoutExpired):
                    logging.warning("Account policy refresh deferred; retrying")
                next_policy_check = time.monotonic() + 5
            if tunnel:
                tunnel.reconcile()
            if codex_tunnel:
                codex_tunnel.reconcile()
            workers.reconcile()
            stop.wait(0.5)
    finally:
        stop.set()
        for monitor in progress_threads:
            monitor.join(timeout=2)
        if tunnel:
            tunnel.close()
        if codex_tunnel:
            codex_tunnel.close()
        if codex_cloud:
            codex_cloud.shutdown()
            codex_cloud.server_close()
        if discovery:
            discovery.shutdown()
            discovery.server_close()
        if cloud:
            cloud.shutdown()
            cloud.server_close()
        server.shutdown()
        server.server_close()
        workers.close()


if __name__ == '__main__':
    main()
