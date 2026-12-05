"""Assemble an offline gateway cutover candidate without changing live source."""
import argparse
from pathlib import Path
import shutil

from prepare_cloud_account_candidate import replace_once, ensure_config_fields, wire_standby_owner, wire_recovery_owner, RECOVERY_SCRIPTS


def prepare_gateway(repo, output, *, setup_panel=False):
    if type(setup_panel) is not bool:raise ValueError("Invalid setup panel build selection")
    if output.exists():
        raise ValueError('Candidate output must not already exist')
    shutil.copytree(repo / 'whatsapp_mcp_gateway', output,
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for name in ('direct_tunnel.py', 'gateway_routes.py'):
        shutil.copy(repo / 'candidates' / name, output / name)
    dockerfile = (output / 'Dockerfile').read_text()
    dockerfile = replace_once(dockerfile, 'COPY pilot.py run.py ', 'COPY direct_tunnel.py gateway_routes.py pilot.py run.py ')
    (output / 'Dockerfile').write_text(dockerfile)
    source = (output / 'run.py').read_text()
    source = replace_once(source, 'Local pilot did not become ready; tunnel clients were not started.',
                          'Gateway startup or runtime failed; managed cleanup is required.')
    source = replace_once(source, 'from pathlib import Path',
                          'from pathlib import Path\nimport tempfile\nfrom gateway_routes import gateway_routes')
    source = replace_once(source, "    try:accounts=settings(json.loads(Path('/data/options.json').read_text()))", """    certificates = None
    try:
        options = json.loads(Path('/data/options.json').read_text())
        accounts = settings(options)
        certificates = tempfile.TemporaryDirectory(prefix='cloud-certificates-')
        route_specs = gateway_routes(options, accounts, certificates.name)""")
    source = replace_once(source, "        print('Pilot requires separate valid tunnel IDs and runtime keys for both accounts; configure the HA app options.',flush=True)",
        "        if certificates is not None: certificates.cleanup()\n        print('Gateway route configuration is invalid; no tunnel clients were started.',flush=True)")
    start = source.index('        for account,tunnel,key in accounts:')
    end = source.index('        while all(child.poll()', start)
    source = source[:start] + """        for spec in route_specs:
            if stopping:return 0
            children.append(subprocess.Popen(list(spec.argv),env=spec.env))
""" + source[end:]
    source = replace_once(source, '            except subprocess.TimeoutExpired:child.kill();child.wait()',
        '            except subprocess.TimeoutExpired:child.kill();child.wait()\n        certificates.cleanup()')
    if setup_panel:
        for name in ('setup_ingress.py','setup_daemon.py','setup_supervisor.py','setup_view.py','setup_storage.py','private_child.py'):
            shutil.copy(repo/'candidates'/name,output/name)
        shutil.copy(repo/'scripts/cloud_maintenance_gate.py',output/'cloud_maintenance_gate.py')
        dockerfile=(output/'Dockerfile').read_text()
        dockerfile += '\nCOPY setup_ingress.py setup_daemon.py setup_supervisor.py setup_view.py setup_storage.py private_child.py cloud_maintenance_gate.py /app/\n'
        (output/'Dockerfile').write_text(dockerfile)
        source=replace_once(source,'from gateway_routes import gateway_routes',
            'from gateway_routes import gateway_routes\nfrom setup_supervisor import SetupChild\nfrom setup_view import gateway_page\nfrom setup_storage import check_private_storage\nfrom cloud_maintenance_gate import MaintenanceError')
        source=replace_once(source,'    children=[]','    panel=None\n    children=[]')
        source=replace_once(source,"        children.append(subprocess.Popen([sys.executable,'/app/pilot.py']))", """        try:
            check_private_storage()
            panel=SetupChild(gateway_page({'person-'+a:options.get('person_'+a+'_route_mode','pilot') for a in ('a','b')}),drop_privileges=True)
        except MaintenanceError:
            print('Setup review unavailable; cloud routes remain independent.',flush=True)
        children.append(subprocess.Popen([sys.executable,'/app/pilot.py']))""")
        source=replace_once(source,'        while all(child.poll() is None for child in children):time.sleep(1)',"""        while all(child.poll() is None for child in children):
            if panel is not None:
                try:panel.check()
                except MaintenanceError:
                    panel.stop(timeout=5);panel=None
                    print('Setup review stopped; cloud routes remain independent.',flush=True)
            time.sleep(1)""")
        cleanup_start=source.index('        for child in children:\n            try:child.wait')
        cleanup_end=source.index('        certificates.cleanup()',cleanup_start)
        cleanup=source[cleanup_start:cleanup_end]
        source=source[:cleanup_start]+'        try:\n'+''.join('    '+line+'\n' for line in cleanup.splitlines())+\
            '        finally:\n            try:\n                if panel is not None:panel.stop(timeout=5)\n            finally:certificates.cleanup()'+source[cleanup_end+len('        certificates.cleanup()'):]

    observer_files = ('gateway_observation.py','maintenance_supervisor.py','maintenance_daemon.py','private_child.py')
    observer_scripts = ('cloud_maintenance_gate.py','cloud_maintenance_client.py','cloud_maintenance_config.py',
        'cloud_maintenance_rpc.py','cloud_maintenance_controller.py','cloud_maintenance_provision.py',
        'cloud_maintenance_status.py','cloud_maintenance_status_config.py','cloud_standby_request.py', 'cloud_standby_transport.py', 'cloud_standby_service.py', 'cloud_standby_authorization.py', 'cloud_standby_callback_config.py', 'cloud_observation_provision.py','cloud_account_observation.py',
        'cloud_observation_server.py','cloud_observation_transport.py','cloud_observation_service.py',
        'cloud_observation_startup.py','cloud_account_state_reader.py','cloud_protected_inventory.py','cloud_protected_files.py')
    observer_scripts += RECOVERY_SCRIPTS
    for name in observer_files:shutil.copy(repo/'candidates'/name,output/name)
    for name in observer_scripts:shutil.copy(repo/'scripts'/name,output/name)
    dockerfile=(output/'Dockerfile').read_text()
    dockerfile+='\nCOPY '+' '.join(observer_files+observer_scripts)+' /app/\n'
    (output/'Dockerfile').write_text(dockerfile)
    source=replace_once(source,'from gateway_routes import gateway_routes',
        'from gateway_routes import gateway_routes\nfrom gateway_observation import GatewayObservation\nfrom cloud_observation_startup import validate_startup_binding, load_startup_binding')
    source=replace_once(source,'def main():','def main(*, observation_binding=None):')
    source=replace_once(source,"        options = json.loads(Path('/data/options.json').read_text())",
        "        if observation_binding is None:\n            observation_binding = load_startup_binding(Path('/data'), 'gateway', {})\n        observation_artifact = validate_startup_binding(observation_binding, 'gateway', {})\n        options = json.loads(Path('/data/options.json').read_text())")
    source=replace_once(source,'    children=[]','    observation=None\n    children=[]')
    # Setup review may precede the pilot; start the lifecycle owner before either.
    start=source.index('    try:\n',source.index('    signal.signal(signal.SIGTERM,stop)'))
    source=source[:start]+source[start:].replace('    try:\n',
        "    try:\n        if observation_artifact:\n            observation=GatewayObservation('/data',observation_artifact)\n",1)
    if not setup_panel:
        source=replace_once(source,'        while all(child.poll() is None for child in children):time.sleep(1)',
            '        while all(child.poll() is None for child in children):\n            if observation is not None:observation.check()\n            time.sleep(1)')
    else:
        source=replace_once(source,'        while all(child.poll() is None for child in children):\n',
            '        while all(child.poll() is None for child in children):\n            if observation is not None:observation.check()\n')
    start=source.index('    finally:\n        stop()')
    end=source.index("\nif __name__",start)
    original=source[start+len('    finally:\n'):end].rstrip('\n')
    panel_arg='panel' if setup_panel else 'None'
    source=source[:start]+('    finally:\n        if observation is not None:\n'
        f'            observation.close(children,{panel_arg},certificates,failure_pending=sys.exc_info()[0] is not None or not stopping,standby_service=standby_service)\n'
        '        else:\n'+'\n'.join('    '+line for line in original.splitlines())+'\n')+source[end:]
    source=replace_once(source,'import tempfile','import tempfile\nimport threading')
    source=replace_once(source,'def main(*, observation_binding=None):',
        "def main(*, observation_binding=None, standby_requested=None):\n    if standby_requested is not None and type(standby_requested) is not threading.Event:\n        raise ValueError('Invalid parent standby request')")
    source=replace_once(source,"        options = json.loads(Path('/data/options.json').read_text())",
        "        if standby_requested is not None and not observation_artifact:\n            raise ValueError('Standby requires bound observation')\n        options = json.loads(Path('/data/options.json').read_text())")
    source=replace_once(source,'        while all(child.poll() is None for child in children):\n',
        '        while all(child.poll() is None for child in children):\n'
        '            if standby_service is not None:standby_service.check()\n'
        '            if standby_requested is not None and standby_requested.is_set():\n'
        f'                observation.standby(children,{panel_arg})\n'
        '                if standby_requests is not None:standby_requests.mark_held()\n'
        '                while not stopping:\n'
        '                    if standby_service is not None:standby_service.check()\n'
        '                    observation.check()\n'
        '                    time.sleep(.25)\n'
        '                return 0\n')
    source = wire_recovery_owner(wire_standby_owner(source, 'gateway'), 'gateway')
    compile(source, str(output / 'run.py'), 'exec')
    (output / 'run.py').write_text(source)
    config = (output / 'config.yaml').read_text()
    defaults, schema = '', ''
    for account in ('a', 'b'):
        prefix = 'person_' + account
        defaults += '  ' + prefix + '_route_mode: pilot\n'
        schema += '  ' + prefix + '_route_mode: list(pilot|direct)?\n'
        for suffix, kind in (('_cloud_upstream_url', 'str?'), ('_cloud_token', 'password?'), ('_cloud_ca_pem', 'str?')):
            schema += '  ' + prefix + suffix + ': ' + kind + '\n'
    config = ensure_config_fields(config, 'options', defaults)
    config = ensure_config_fields(config, 'schema', schema)
    if setup_panel:
        config = config.replace('ingress_port: 8100', 'ingress_port: 8099') + '\npanel_title: WhatsApp setup\npanel_icon: mdi:chat\n'
    (output / 'config.yaml').write_text(config)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--setup-panel',action='store_true',help='Build the experimental read-only ingress review profile')
    args = parser.parse_args()
    prepare_gateway(Path(__file__).resolve().parents[1], args.output, setup_panel=args.setup_panel)
