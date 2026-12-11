"""Assemble isolated A/B build contexts; never edits release source or HA.

The revision must be the checked-out reviewed project commit, provided by CI.
Build contexts contain source only; no runtime credentials or approval manifest.
"""
import argparse
from pathlib import Path
import re
import shutil



OBSERVATION_SCRIPTS = (
    'cloud_protocol_json.py',
    'cloud_consent_callback.py',
    'cloud_consent_policy.py',
    'cloud_maintenance_gate.py',
    'cloud_maintenance_protocol.py',
    'cloud_maintenance_client.py',
    'cloud_maintenance_config.py',
    'cloud_maintenance_rpc.py',
    'cloud_maintenance_controller.py',
    'cloud_maintenance_provision.py',
    'cloud_maintenance_status.py',
    'cloud_maintenance_status_config.py',
    'cloud_standby_request.py',
    'cloud_standby_transport.py',
    'cloud_standby_service.py',
    'cloud_standby_authorization.py',
    'cloud_standby_callback_config.py',
    'cloud_observation_provision.py',
    'cloud_account_observation.py',
    'cloud_observation_server.py',
    'cloud_observation_transport.py',
    'cloud_observation_service.py',
    'cloud_observation_startup.py',
    'cloud_account_state_reader.py',
    'cloud_protected_inventory.py',
    'cloud_protected_files.py',
)


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError('Candidate source anchor changed; review integration')
    return text.replace(old, new, 1)


def ensure_config_fields(text, section, fields):
    """Keep published HA fields once; reject incompatible release metadata.

    These build-time mappings contain simple, two-space scalar fields only.
    Runtime options and YAML supplied by users never pass through this helper.
    """
    matches = list(re.finditer(r'^' + re.escape(section) + r':\n', text, re.M))
    if len(matches) != 1:
        raise ValueError('Expected exactly one HA configuration section')
    start = matches[0].end()
    end = re.search(r'^\S', text[start:], re.M)
    body = text[start:start + end.start()] if end else text[start:]
    missing = []
    for line in fields.splitlines():
        if not re.fullmatch(r'  [a-z][a-z0-9_]*: .+', line):
            raise ValueError('Unsupported generated HA field')
        key = line.split(':', 1)[0]
        existing = re.findall(r'^' + re.escape(key) + r':[^\n]*$', body, re.M)
        if existing and existing != [line]:
            raise ValueError('Conflicting or duplicate HA cloud field')
        if not existing:
            missing.append(line + '\n')
    return text[:start] + ''.join(missing) + text[start:]


def wire_standby_owner(source, role):
    source = replace_once(source, 'def main(*, observation_binding=None, standby_requested=None):',
        'def _run_parent(*, observation_binding=None, standby_requested=None, standby_requests=None, standby_authorize=None, standby_owner=None):\n    standby_service = None')
    guard = "        if standby_requested is not None and not observation_artifact:"
    features = '{}' if role == 'gateway' else 'observation_features'
    root = "Path('/data')" if role == 'gateway' else 'DATA'
    source = replace_once(source, 'from cloud_observation_startup import',
        'from cloud_standby_service import open_standby\nfrom cloud_standby_callback_config import load_parent_callback\nfrom cloud_observation_startup import')
    source = replace_once(source, guard,
        "        if observation_artifact and standby_authorize is None and standby_requests is None and standby_requested is None:\n"
        f"            standby_authorize = load_parent_callback({root}, '{role}', observation_artifact, {features})\n"
        "        if standby_authorize is not None:\n"
        "            if not observation_artifact:raise ValueError('Standby requires bound observation')\n"
        f"            standby_service = open_standby({root}, '{role}', observation_artifact, {features}, standby_authorize)\n"
        "            standby_owner.callback(standby_service.close)\n"
        "            standby_service.check()\n"
        "            standby_requests = standby_service.requests\n"
        "            standby_requested = standby_requests.event\n"
        "        if standby_requests is not None:\n"
        "            from cloud_protected_inventory import observation_profile\n"
        f"            standby_profile = observation_profile('{role}', {features}, observation_artifact, root_owner=0, traversable_directories=True)\n"
        f"            standby_requests.verify_binding('{role}', standby_profile['profile_digest'])\n" + guard)
    # Invalidate status before the existing cleanup can tear down its evidence.
    cleanup = '    finally:\n        if observation is not None:' if role == 'gateway' else '    finally:\n        try:\n            finish_managed_children('
    source = replace_once(source, cleanup,
        cleanup.replace('    finally:\n', '    finally:\n        if standby_requests is not None:standby_requests.close()\n', 1))
    wrapper = """
def main(*, observation_binding=None, standby_requested=None, standby_requests=None, standby_authorize=None):
    from contextlib import ExitStack
    if standby_authorize is not None and (not callable(standby_authorize) or standby_requests is not None or standby_requested is not None):
        raise ValueError('Invalid standby startup authorization provider')
    if standby_requests is not None:
        from cloud_standby_request import ParentStandbyRequests
        if type(standby_requests) is not ParentStandbyRequests or standby_requested is not None:
            raise ValueError('Invalid parent standby owner')
        standby_requested = standby_requests.event
    with ExitStack() as standby_owner:
        try:
            return _run_parent(observation_binding=observation_binding,
                standby_requested=standby_requested, standby_requests=standby_requests,
                standby_authorize=standby_authorize, standby_owner=standby_owner)
        finally:
            if standby_requests is not None:standby_requests.close()

"""
    marker = source.index('\nif __name__')
    return source[:marker] + '\n' + wrapper + source[marker:]


RECOVERY_SCRIPTS = ('cloud_recovery_service.py','cloud_account_recovery.py','cloud_recovery_inventory.py',
    'cloud_directory_metadata.py','cloud_recovery_manifest.py','cloud_recovery_worker.py','cloud_backup_worker.py',
    'cloud_recovery_jobs.py','cloud_recovery_rpc.py','cloud_recovery_transport.py')


def wire_recovery_owner(source, role):
    """Explicit trusted injection only; no option/file presence auto-enables access."""
    source = replace_once(source, 'standby_authorize=None, standby_owner=None):',
        'standby_authorize=None, standby_owner=None, recovery_tokens=None):')
    source = replace_once(source, '    standby_service = None',
        '    standby_service = None\n    recovery_service = None')
    source = replace_once(source,
        'def main(*, observation_binding=None, standby_requested=None, standby_requests=None, standby_authorize=None):',
        'def main(*, observation_binding=None, standby_requested=None, standby_requests=None, standby_authorize=None, recovery_tokens=None):')
    source = replace_once(source, '    from contextlib import ExitStack',
        "    from contextlib import ExitStack\n    from cloud_account_observation import _token\n"
        "    if recovery_tokens is not None:\n"
        "        if type(recovery_tokens) not in (tuple,list) or any(not _token(t) for t in recovery_tokens):\n"
        "            raise ValueError('Invalid private recovery startup binding')\n"
        "        recovery_tokens = tuple(recovery_tokens)")
    source = replace_once(source, 'standby_authorize=standby_authorize, standby_owner=standby_owner)',
        'standby_authorize=standby_authorize, standby_owner=standby_owner, recovery_tokens=recovery_tokens)')
    root = "Path('/data')" if role == 'gateway' else 'DATA'
    features = '{}' if role == 'gateway' else 'observation_features'
    hook = "            observation=GatewayObservation('/data',observation_artifact)" if role == 'gateway' else '            observation.check()'
    source = replace_once(source, hook, hook +
        "\n        if recovery_tokens is None:\n"
        "            from cloud_recovery_service import load_recovery_activation\n"
        f"            recovery_tokens = load_recovery_activation({root}, '{role}')\n"
        "        if recovery_tokens is not None:\n"
        "            if not observation_artifact:raise ValueError('Recovery requires bound observation')\n"
        "            from cloud_recovery_service import open_recovery\n"
        f"            recovery_service = open_recovery({root}, '{role}', observation_artifact, {features}, other_tokens=recovery_tokens)\n"
        "            standby_owner.callback(recovery_service.close)\n"
        "            recovery_service.check()")
    source = source.replace('standby_service=standby_service)',
        'standby_service=standby_service, recovery_service=recovery_service)')
    if role == 'gateway':
        # Preserve indentation of both active and held loops.
        lines=[]
        for line in source.splitlines():
            if line.strip() == 'if standby_service is not None:standby_service.check()':
                lines.append(line[:len(line)-len(line.lstrip())]+'if recovery_service is not None:recovery_service.check()')
            lines.append(line)
        source='\n'.join(lines)+'\n'
    return source


def write_invocation_timing(repo, destination):
    from runpy import run_path
    seconds = run_path(str(repo / 'whatsapp_mcp/invocation_timing.py'))['INVOCATION_WINDOW_SECONDS']
    destination.write_text(f'package store\n\nconst InvocationWindowSeconds = {seconds}\n')


def prepare(repo, output, account, revision, *, reactions=False):
    if account not in ('a', 'b') or not isinstance(revision, str) or not re.fullmatch(r'[a-f0-9]{40}', revision):
        raise ValueError('Invalid candidate build identity')
    if type(reactions) is not bool:
        raise ValueError('Invalid reaction build selection')
    source = repo / ('whatsapp_mcp_refael' if account == 'a' else 'whatsapp_mcp_ortal')
    from candidate_context import ACCOUNT_FILES, candidate_context
    with candidate_context(source, output, ACCOUNT_FILES) as staged:
        _assemble_account(repo, staged, account, revision, reactions)


def _assemble_account(repo, output, account, revision, reactions):
    from candidate_context import CLOUD_SCOPE_GO, MEDIA_BRIDGE_GO, MEDIA_MODULES, copy_inputs
    candidate = repo / 'candidates' / 'cloud-scope'
    go_dir = output / 'cloud_scope'
    go_dir.mkdir()
    write_invocation_timing(repo, output / "invocation_timing.go")
    copy_inputs(candidate, go_dir, CLOUD_SCOPE_GO)
    copy_inputs(repo / 'candidates/media-bridge', go_dir, MEDIA_BRIDGE_GO)
    media_dir = output / 'cloud_media'
    media_dir.mkdir()
    for name in ("drive_staging.py", "drive_delivery.py", "drive_jobs.py", "http_response.py"):
        shutil.copy(repo / "whatsapp_mcp_gateway" / name, media_dir / name)
    copy_inputs(repo / 'candidates', media_dir, MEDIA_MODULES)
    for name in ('managed_runtime.py', 'private_child.py', 'invocation_supervisor.py', 'invocation_daemon.py', 'invocation_registry.py', 'invocation_queue.py', 'invocation_dispatch.py', 'invocation_lifecycle.py', 'maintenance_daemon.py', 'maintenance_supervisor.py'):
        shutil.copy(repo / 'candidates' / name, media_dir / name)
    for name in OBSERVATION_SCRIPTS + (
            'cloud_parent_resume.py', 'cloud_resume_transport.py',
            'cloud_resume_authorization.py', 'cloud_backend_health_startup.py'):
        shutil.copy(repo / 'scripts' / name, media_dir / name)
    for name in RECOVERY_SCRIPTS:
        shutil.copy(repo / 'scripts' / name, media_dir / name)
    shutil.copy(candidate / 'main.patch', output / 'cloud-main.patch')
    shutil.copy(repo / 'candidates/media-download-cleanup.patch', output / 'media-download-cleanup.patch')
    shutil.copy(candidate / 'cloud_provision.py', output / 'cloud_provision.py')
    dockerfile = (output / 'Dockerfile').read_text()
    dockerfile = replace_once(dockerfile, 'WORKDIR /src', 'ARG CLOUD_BUILD_REVISION=' + revision + '\nWORKDIR /src')
    dockerfile = replace_once(dockerfile, 'RUN patch -p1 < /tmp/media-stream.patch',
        'COPY invocation_timing.go /src/internal/store/\nCOPY cloud_scope/ /src/internal/mcpserver/\nCOPY cloud-main.patch /tmp/cloud-main.patch\nCOPY media-download-cleanup.patch /tmp/media-download-cleanup.patch\nRUN patch -p1 < /tmp/media-stream.patch')
    dockerfile = replace_once(dockerfile, ' && rm /tmp/cloud-write-preflight.patch',
        ' && patch -p1 < /tmp/media-download-cleanup.patch \\\n && patch -p1 < /tmp/cloud-main.patch \\\n && rm /tmp/media-download-cleanup.patch /tmp/cloud-main.patch /tmp/cloud-write-preflight.patch')
    dockerfile = replace_once(dockerfile, '-X main.version=0.6.1-ha-${APP_VERSION}',
        '-X main.version=0.6.1-ha-${APP_VERSION} -X github.com/StephanMeijer/whatsapp-mcp/internal/mcpserver.CloudBuildRevision=${CLOUD_BUILD_REVISION}')
    dockerfile = replace_once(dockerfile, 'COPY run.py /run.py', 'COPY cloud_provision.py /cloud_provision.py\nCOPY cloud_media/ /\nCOPY run.py /run.py')
    if reactions:
        reaction_root = repo / 'candidates' / 'reactions'
        shutil.copy(reaction_root / 'reaction_provision.py', output / 'reaction_provision.py')
        dockerfile = replace_once(dockerfile, 'COPY run.py /run.py', 'COPY reaction_provision.py /reaction_provision.py\nCOPY run.py /run.py')
        for component, path in (('store', 'reactions.go'), ('wa', 'wa/reaction_events.go'),
                                ('mcpserver', 'mcpserver/reactions_read.go')):
            destination = output / 'reaction_source' / component
            destination.mkdir(parents=True)
            shutil.copy(reaction_root / path, destination)
        for name in ('store', 'events', 'cloud'):
            shutil.copy(reaction_root / (name + '.patch'), output / ('reaction-' + name + '.patch'))
        dockerfile = replace_once(dockerfile, 'COPY cloud_scope/ /src/internal/mcpserver/',
            'COPY reaction_source/ /src/internal/\nCOPY reaction-*.patch /tmp/\nCOPY cloud_scope/ /src/internal/mcpserver/')
        dockerfile = replace_once(dockerfile, ' && rm /tmp/media-download-cleanup.patch',
            ' && patch -p1 < /tmp/reaction-store.patch && patch -p1 < /tmp/reaction-events.patch && patch -p1 < /tmp/reaction-cloud.patch && rm /tmp/reaction-*.patch && rm /tmp/media-download-cleanup.patch')
    (output / 'Dockerfile').write_text(dockerfile)
    entrypoint = (output / 'run.py').read_text()
    entrypoint = replace_once(entrypoint, 'from slack_signal import run as run_slack_signal',
        'from slack_signal import run as run_slack_signal\nfrom cloud_provision import configure_cloud, cloud_nginx_location\nfrom media_provision import configure_media\nfrom media_reconciliation_provision import configure_archive\nfrom media_download_provision import configure_download\nfrom media_supervisor import MediaChild, finish_media_children')
    entrypoint = replace_once(entrypoint, '    # Local event datagrams',
        f"    cloud_ready = configure_cloud(cfg, DATA, 'person-{account}', token, UID, GID, env)\n    cloud_ready = configure_download(cfg, DATA, 'person-{account}', cloud_ready, UID, GID, env)\n    media_owner = configure_media(cfg, DATA, 'person-{account}', cloud_ready, UID, GID, env)\n    configure_archive(cfg, DATA, 'person-{account}', media_owner, UID, GID, env)\n    # Local event datagrams")
    entrypoint = replace_once(entrypoint, '    proc = subprocess.Popen(',
        f"    media_child = MediaChild(media_owner, 'person-{account}', UID, GID, archive_enabled=env.get('HA_DOT_ARCHIVE_ENABLED') == 'true', maintenance_enabled=env.get('HA_DOT_MAINTENANCE_ENABLED') == 'true')\n    proc = subprocess.Popen(")
    entrypoint = replace_once(entrypoint, '        proc.terminate()', '        media_child.stop()\n        proc.terminate()')
    entrypoint = replace_once(entrypoint, '    code = proc.wait()',
        '    code = proc.wait()\n    media_child.stop()')
    entrypoint = replace_once(entrypoint, '""")\n        subprocess.run(["nginx", "-t"',
        '''""".replace("        location / { return 404; }", cloud_nginx_location(cloud_ready) + "        location / { return 404; }"))
        subprocess.run(["nginx", "-t"''')
    # Guard startup exceptions as well as normal exit. The supervisor lock
    # outlives both children, including an interrupted TLS/ingress setup.
    start = entrypoint.index('    media_child = MediaChild(')
    end = entrypoint.index('\nif __name__', start)
    body = entrypoint[start:end].rstrip('\n')
    entrypoint = (entrypoint[:start] + '    media_child = proc = None\n    try:\n' +
                  '\n'.join('    ' + line if line else '' for line in body.splitlines()) +
                  '\n    finally:\n        finish_media_children(media_child, proc, media_owner)\n' + entrypoint[end:])
    if reactions:
        entrypoint = replace_once(entrypoint, 'from cloud_provision import configure_cloud, cloud_nginx_location',
            'from cloud_provision import configure_cloud, cloud_nginx_location\nfrom reaction_provision import configure_reactions')
        entrypoint = replace_once(entrypoint, '    # Local event datagrams',
            '    configure_reactions(cfg, cloud_ready, env)\n    # Local event datagrams')
    entrypoint = replace_once(entrypoint, 'from media_supervisor import MediaChild, finish_media_children',
        'import sys\nfrom media_supervisor import MediaChild, finish_media_children\nfrom maintenance_supervisor import MaintenanceChild\nfrom invocation_supervisor import InvocationChild\nfrom invocation_registry import load_registry\nfrom managed_runtime import wait_managed_backend, finish_managed_children')
    entrypoint = replace_once(entrypoint, '    cfg = options()',
        "    cfg = options()\n    maintenance_enabled = os.environ.get('HA_DOT_MAINTENANCE_ENABLED') == 'true'")
    entrypoint = replace_once(entrypoint, '    registry_path = DATA / "slack-watch-chats.json"',
        f"    registry_path = load_registry(DATA / 'store' / 'invocation-registry', 'person-{account}', uid=UID) if maintenance_enabled else DATA / 'slack-watch-chats.json'")
    entrypoint = replace_once(entrypoint, '    # Local event datagrams',
        f"    if maintenance_enabled: env['HA_DOT_MAINTENANCE_ACCOUNT'] = 'person-{account}'\n    # Local event datagrams")
    entrypoint = replace_once(entrypoint, '    media_child = proc = None',
        '    controller_child = publisher_child = media_child = proc = None\n    managed_stop = threading.Event()')
    entrypoint = replace_once(entrypoint, '        media_child = MediaChild(',
        f"""        if maintenance_enabled:
            signal.signal(signal.SIGTERM, lambda *_: managed_stop.set())
            signal.signal(signal.SIGINT, lambda *_: managed_stop.set())
            controller_child = MaintenanceChild('person-{account}', UID, GID,
                cloud=cloud_ready, download=env.get('HA_DOT_DOWNLOAD_ENABLED') == 'true',
                media=media_owner is not None, archive=env.get('HA_DOT_ARCHIVE_ENABLED') == 'true',
                publisher=bool(webhook or bot_token))
            if managed_stop.is_set(): return 0
            if event_socket is not None:
                publisher_child = InvocationChild('person-{account}', UID, GID, {{
                    'webhook': webhook, 'bot_token': bot_token,
                    'channel': cfg.get('slack_channel', '').strip(), 'watch_chat': watch_jid,
                    'watch_map': watch_map, 'account_label': cfg.get('account_label', 'PERSONAL_{account.upper()}')
                }}, event_socket)
            if managed_stop.is_set(): return 0
        media_child = MediaChild(""")
    entrypoint = replace_once(entrypoint, '        proc = subprocess.Popen(',
        '        if maintenance_enabled and managed_stop.is_set(): return 0\n        if maintenance_enabled: media_child.check()\n        proc = subprocess.Popen(')
    entrypoint = replace_once(entrypoint, '        if webhook or bot_token:\n            threading.Thread(target=run_slack_signal',
        '        if (webhook or bot_token) and not maintenance_enabled:\n            threading.Thread(target=run_slack_signal')
    entrypoint = replace_once(entrypoint, '            media_child.stop()\n            proc.terminate()',
        '            if maintenance_enabled:\n                managed_stop.set()\n                return\n            media_child.stop()\n            proc.terminate()')
    entrypoint = replace_once(entrypoint, '        code = proc.wait()\n        media_child.stop()',
        '        code = wait_managed_backend(proc, controller_child, publisher_child, managed_stop, media_child) if maintenance_enabled else proc.wait()\n        if not maintenance_enabled: media_child.stop()')
    entrypoint = replace_once(entrypoint, '        finish_media_children(media_child, proc, media_owner)',
        '        try:\n            finish_managed_children(controller_child, publisher_child, media_child, proc, media_owner, failure_pending=sys.exc_info()[0] is not None)\n        finally:\n            if event_socket is not None: event_socket.close()')
    entrypoint = replace_once(entrypoint, 'def main():', 'def main(*, observation_binding=None):')
    entrypoint = replace_once(entrypoint, 'from maintenance_supervisor import MaintenanceChild',
        'from maintenance_supervisor import MaintenanceChild\nfrom cloud_backend_health_startup import backend_health_ready\nfrom cloud_observation_startup import validate_startup_binding, load_startup_binding\nfrom cloud_observation_service import open_observation')
    entrypoint = replace_once(entrypoint, '    controller_child = publisher_child = media_child = proc = None',
        '    observation = None\n    controller_child = publisher_child = media_child = proc = None')
    entrypoint = replace_once(entrypoint, '        if maintenance_enabled:\n            signal.signal',
        f"""        observation_features = dict(generated_token=not bool(cfg.get('mcp_token', '').strip()),
            tls=bool(cfg.get('tls_host', '').strip()), cloud=bool(cloud_ready),
            download=env.get('HA_DOT_DOWNLOAD_ENABLED') == 'true', media=media_owner is not None,
            archive=env.get('HA_DOT_ARCHIVE_ENABLED') == 'true', managed=maintenance_enabled,
            publisher=bool(webhook or bot_token))
        if observation_binding is None:
            observation_binding = load_startup_binding(DATA, 'person-{account}', observation_features)
        observation_artifact = validate_startup_binding(observation_binding, 'person-{account}', observation_features)
        env.pop('HA_DOT_OPERATOR_HEALTH_ENABLED', None)
        if backend_health_ready(DATA, 'person-{account}', observation_artifact, observation_features, uid=UID, gid=GID, legacy_token=token):
            env['HA_DOT_OPERATOR_HEALTH_ENABLED'] = 'true'
        if maintenance_enabled:
            signal.signal""")
    entrypoint = replace_once(entrypoint, '                publisher=bool(webhook or bot_token))',
        "                publisher=bool(webhook or bot_token),\n                status_directory=str(DATA / 'cloud-maintenance/observation') if observation_artifact else None)")
    # Open after ordinary TLS/config startup has produced its declared files, but
    # before entering the runtime wait. Private material is never provisioned here.
    entrypoint = replace_once(entrypoint, '        code = wait_managed_backend(',
        f"        if observation_artifact:\n            observation = open_observation(DATA, 'person-{account}', observation_artifact, observation_features)\n            observation.check()\n        code = wait_managed_backend(")
    entrypoint = replace_once(entrypoint, 'managed_stop, media_child) if maintenance_enabled',
        'managed_stop, media_child, observation=observation) if maintenance_enabled')
    entrypoint = replace_once(entrypoint, 'failure_pending=sys.exc_info()[0] is not None)',
        'failure_pending=sys.exc_info()[0] is not None, observation=observation)')
    entrypoint = replace_once(entrypoint, 'def main(*, observation_binding=None):',
        "def main(*, observation_binding=None, standby_requested=None):\n    if standby_requested is not None and type(standby_requested) is not threading.Event:\n        raise ValueError('Invalid parent standby request')")
    entrypoint = replace_once(entrypoint, "    maintenance_enabled = os.environ.get('HA_DOT_MAINTENANCE_ENABLED') == 'true'",
        "    maintenance_enabled = os.environ.get('HA_DOT_MAINTENANCE_ENABLED') == 'true'\n    if standby_requested is not None and not maintenance_enabled:\n        raise ValueError('Standby requires managed runtime')")
    entrypoint = replace_once(entrypoint, "        if maintenance_enabled:\n            signal.signal",
        "        if standby_requested is not None and not observation_artifact:\n            raise ValueError('Standby requires bound observation')\n        if maintenance_enabled:\n            signal.signal")
    entrypoint = replace_once(entrypoint, 'managed_stop, media_child, observation=observation) if maintenance_enabled',
        'managed_stop, media_child, observation=observation, standby_requested=standby_requested) if maintenance_enabled')
    entrypoint = replace_once(entrypoint, 'standby_requested=standby_requested) if maintenance_enabled',
        'standby_requested=standby_requested, standby_requests=standby_requests) if maintenance_enabled')
    entrypoint = replace_once(entrypoint, 'standby_requests=standby_requests) if maintenance_enabled',
        'standby_requests=standby_requests, standby_service=standby_service) if maintenance_enabled')
    entrypoint = replace_once(entrypoint, 'failure_pending=sys.exc_info()[0] is not None, observation=observation)',
        'failure_pending=sys.exc_info()[0] is not None, observation=observation, standby_service=standby_service)')
    entrypoint = wire_recovery_owner(wire_standby_owner(entrypoint, 'person-'+account), 'person-'+account)
    from wire_account_resume import wire
    entrypoint = wire(entrypoint,account,replace_once)
    compile(entrypoint, str(output / 'run.py'), 'exec')
    (output / 'run.py').write_text(entrypoint)
    config = (output / 'config.yaml').read_text()
    config = ensure_config_fields(config, 'schema', '  cloud_drive_config: password?\n')
    config = ensure_config_fields(config, 'options', '  cloud_endpoint_enabled: false\n  cloud_endpoint_token: ""\n  cloud_endpoint_policy: ""\n')
    config = ensure_config_fields(config, 'schema', '  cloud_endpoint_enabled: bool?\n  cloud_endpoint_token: password?\n  cloud_endpoint_policy: str?\n')
    config = ensure_config_fields(config, 'options', '  cloud_media_enabled: false\n  cloud_media_config: ""\n')
    config = ensure_config_fields(config, 'schema', '  cloud_media_enabled: bool?\n  cloud_media_config: str?\n')
    config = ensure_config_fields(config, 'options', '  cloud_archive_enabled: false\n  cloud_archive_config: ""\n')
    config = ensure_config_fields(config, 'schema', '  cloud_archive_enabled: bool?\n  cloud_archive_config: str?\n')
    config = ensure_config_fields(config, 'options', '  cloud_download_enabled: false\n  cloud_download_config: ""\n')
    config = ensure_config_fields(config, 'schema', '  cloud_download_enabled: bool?\n  cloud_download_config: str?\n')
    config = ensure_config_fields(config, 'options', '  cloud_authorization_status_enabled: false\n')
    config = ensure_config_fields(config, 'schema', '  cloud_authorization_status_enabled: bool?\n')
    for capability in ('group_admin', 'invite_links', 'status'):
        config = ensure_config_fields(config, 'options', f'  cloud_{capability}_enabled: false\n')
        config = ensure_config_fields(config, 'schema', f'  cloud_{capability}_enabled: bool?\n')
    if reactions:
        config = ensure_config_fields(config, 'options', '  cloud_reaction_read_enabled: false\n')
        config = ensure_config_fields(config, 'schema', '  cloud_reaction_read_enabled: bool?\n')
    (output / 'config.yaml').write_text(config)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--account', choices=['a', 'b'], required=True)
    parser.add_argument('--revision', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--reactions', action='store_true', help='Include unshipped reaction archive/read candidate; does not enable read exposure')
    args = parser.parse_args()
    prepare(Path(__file__).resolve().parents[1], args.output, args.account, args.revision, reactions=args.reactions)
