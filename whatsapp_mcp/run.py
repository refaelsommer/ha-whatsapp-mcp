"""Start the single HA app's local account manager and ingress UI."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import logging
import signal
import time
from threading import Event

from archive_client import paired_identity
from automation_library import AutomationLibrary
from cloud_listener import CloudServer
from scoped_endpoint import configured_catalog
from dashboard import Dashboard
from member_runtime import configure_member_runtime
from runtime_lifecycle import RuntimeLifecycle
from services_provider import ServicesProvider
from runtime_config import (DASHBOARD_PORT, SHARED_MCP_PORT, CODEX_MCP_PORT, GROK_MCP_PORT,
                            POLICY_REFRESH_SECONDS, WORKER_POLL_SECONDS)
from tunnel import Tunnel


def refresh_invocation_names(workers, routes, profiles, catalog, library, lists):
    """Refresh the native matcher and its source verifier as one account policy."""
    native = {route['ref']: route for route in routes if 'url' not in route}
    for ref in lists.base:
        profile = profiles[ref]
        signal = profile['signal']
        if lists.signal(ref)['invocation_names'] == signal['invocation_names']:
            continue
        with workers.account_locks[ref]:
            names = lists.signal(ref)['invocation_names']
            if names == signal['invocation_names']:
                continue
            workers.stop_for_policy_reload(ref)
            profile['signal'] = dict(signal, invocation_names=names)
            if ref not in native:
                continue
            try:
                rebuilt = configured_catalog([native[ref]], profiles, workers.approvals,
                                             library, lists, workers.source_handlers, workers)
            except Exception:
                profile['signal'] = signal
                raise
            replace_routes(catalog, rebuilt, ref)


def replace_routes(catalog, rebuilt, ref):
    catalog.endpoints[ref] = rebuilt.endpoints[ref]
    catalog.routes.update(rebuilt.routes)
    catalog.invocation_providers.update(rebuilt.invocation_providers)


def refresh_write_routes(accounts, workers, routes, profiles, catalog, library, lists):
    from chat_permissions import invocation_write_bindings
    for route in routes:
        ref = route['ref']
        if 'url' in route or ref not in profiles:
            continue
        bindings = invocation_write_bindings(accounts, ref, profiles[ref])
        if bindings == workers.approvals.write_bindings.get(ref, {}):
            continue
        # Wait only for an actual manifest change, then re-read approvals in
        # case the dashboard changed them while this account was sending.
        with workers.account_locks[ref]:
            bindings = invocation_write_bindings(accounts, ref, profiles[ref])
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
            replace_routes(catalog, rebuilt, ref)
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
    services = ServicesProvider.create(root, storage, options)
    stop = Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    with RuntimeLifecycle(stop) as lifecycle:
        lifecycle.callback(services.workers.close)
        run_services(root, storage, options, services, lifecycle)


def start_cloud_monitors(lifecycle, services, catalog, members):
    from assignments import notify
    from invocation_outbox import consume
    from member_wakes import publish
    from scoped_progress import BEGIN, SYNC, poll_notices

    accounts, profiles, stop = services.accounts, services.profiles, lifecycle.stop
    if catalog.library:
        for ref in catalog.endpoints:
            if ref in profiles and catalog.name(ref,'invocation_finish_status') in catalog.routes:
                lifecycle.monitor(consume, accounts, catalog, ref, profiles[ref]['token'], stop)
        lifecycle.monitor(notify, accounts, profiles, stop, services, catalog)
    if members.wake_bots:
        lifecycle.monitor(publish, accounts, members.routes, stop, members.shared_signals,
                          members.local_run, members.hosted)
    for endpoint in catalog.endpoints.values():
        if {BEGIN, SYNC} <= endpoint.allowed_tools:
            lifecycle.monitor(poll_notices, accounts, endpoint, stop)


def run_services(root, storage, options, services, lifecycle):
    stop = lifecycle.stop
    accounts, profiles = services.accounts, services.profiles
    workers, lists = services.workers, services.signal_lists
    accounts.require_context_sync = True
    server = lifecycle.own_listener(Dashboard(('0.0.0.0', DASHBOARD_PORT), accounts, workers,
                                              worker_sessions=services.worker_sessions, member_roster=services.member_roster))
    from chat_permissions import initialize, invocation_write_bindings
    initialize(accounts)
    workers.approvals.write_bindings = {ref: invocation_write_bindings(accounts,ref,profile)
                                       for ref,profile in profiles.items()}
    server.signal_lists = lists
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
            pairing = None
            if options.get('owner_phone_pairing'):
                from owner_pairing import OwnerPairing
                pairing = OwnerPairing(services, json.loads(options['owner_phone_pairing']), routes, library)
                workers.approvals.pairing = pairing
                lifecycle.callback(pairing.close)
            catalog = configured_catalog(routes, profiles, workers.approvals, library, lists, workers.source_handlers, workers)
            if pairing and pairing.automatic:
                catalog.paired_phones = pairing.managed
            if library:
                from context_sync import Sync
                accounts.context_sync = catalog.context_sync = Sync(accounts)
            workers.member_providers = catalog.invocation_providers
            server.library = catalog.library = library
            workers.bound_routes = set(catalog.endpoints)
            workers.reaction_observers = {route['ref'] for route in routes if 'url' not in route
                and {'list_messages', 'resolve_chat_by_name'} <= set(route['tools'])}
            server.approval_routes = {ref for ref, endpoint in catalog.endpoints.items()
                                      if 'approve_invoked_chat' in endpoint.allowed_tools}
            if options.get('shared_tunnel_enabled') is True:
                tunnel = Tunnel(options)
                lifecycle.callback(tunnel.close)
            server.catalog = catalog
            cloud = lifecycle.own_listener(CloudServer(SHARED_MCP_PORT, options['shared_cloud_token'], catalog,
                                json.loads(options.get('requester_credentials','{}'))))
        except (KeyError, TypeError, ValueError, OSError):
            raise SystemExit('Invalid private shared cloud configuration') from None
        members = configure_member_runtime(root, options, services, cloud)
        server.member_wake_bots = members.wake_bots
        server.member_review_configured = members.review_configured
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
                                       shared_tunnel_runtime_key=options['codex_tunnel_runtime_key']), port=CODEX_MCP_PORT)
            lifecycle.callback(codex_tunnel.close)
        codex_cloud = lifecycle.own_listener(CloudServer(CODEX_MCP_PORT, token, CodexSends(workers, grants)))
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
        discovery = lifecycle.own_listener(CloudServer(GROK_MCP_PORT, discovery_key, DiscoveryCatalog(catalog, responders), host='0.0.0.0'))
        verifier = root / 'grok-self-trial.sha256'
        runtime_verifier = root / 'grok-runtime.sha256'
        if runtime_verifier.exists():
            from grok_runtime import GrokRuntime
            server.grok_runtime_configured = True
            discovery.extra_principal = (runtime_verifier.read_text().strip(), GrokRuntime(catalog,members.hosted))
        elif verifier.exists():
            from grok_trial import GrokTrial, KEY
            from worker_policy import invocation_routes
            profile = workers.approvals.profile('person-a')
            chat = paired_identity(storage, 'person-a')
            if chat and invocation_routes(profile).get(chat,{}).get('automation') == KEY:
                discovery.extra_principal = (verifier.read_text().strip(), GrokTrial(catalog, chat, accounts.generation('person-a')))
        discovery.principals.update(members.discovery_principals)
    if options.get('context_service'):
        from context_service import ContextService
        config = json.loads(options['context_service'])
        if not cloud or not discovery or not library or not getattr(accounts,'context_sync',None):
            raise ValueError('Both responder listeners are required')
        service = ContextService(accounts.context_sync,config)
        service.catalog = catalog
        for bot,listener in [('grok',discovery),('dot',cloud)]:
            if not service.managed:  # Scope validation only for standalone backups.
                break
            token = config['reader_tokens'][bot]
            if (any(('Bearer '+token).encode() in node.principals for node in (cloud,discovery))
                    or token==options.get('codex_cloud_token') or any(token==p.get('token') for p in profiles.values())):
                raise ValueError('Separate responder credential required')
            service.bind(bot,listener,token)
    # All listeners are bound and all optional configuration has been validated.
    # Only now may a consumer retire old events or notify an external responder.
    if stop.is_set():
        return
    if cloud and members.hosted is not None:
        from member_wakes import start_dashboard_routing
        start_dashboard_routing(accounts, options.get('member_grok_webhook_grant'), options.get('member_grok_webhook_event'))
    server.tunnel = tunnel
    for listener in (cloud, codex_cloud, discovery, server):
        if listener is not None:
            lifecycle.serve(listener)
    if cloud:
        if getattr(accounts, 'context_sync', None):
            lifecycle.monitor(accounts.context_sync.monitor, profiles, stop)
        start_cloud_monitors(lifecycle, services, catalog, members)
    from drive_admin import listen
    lifecycle.monitor(listen, stop)
    next_policy_check = time.monotonic() + POLICY_REFRESH_SECONDS
    while not stop.is_set():
        if time.monotonic() >= next_policy_check:
            try:
                refresh_invocation_names(workers, routes if cloud else (), profiles,
                                         catalog if cloud else None, library if cloud else None, lists)
                for ref in workers.reaction_observers:
                    workers.refresh_reaction_scope(ref)
                if cloud:
                    refresh_write_routes(accounts, workers, routes, profiles, catalog, library, lists)
            except (OSError, sqlite3.Error, ValueError, subprocess.TimeoutExpired):
                logging.warning("Account policy refresh deferred; retrying")
            next_policy_check = time.monotonic() + POLICY_REFRESH_SECONDS
        if tunnel:
            tunnel.reconcile()
        if codex_tunnel:
            codex_tunnel.reconcile()
        if cloud and pairing:
            pairing.reconcile(catalog, lifecycle)
        workers.reconcile()
        stop.wait(WORKER_POLL_SECONDS)


if __name__ == '__main__':
    main()
