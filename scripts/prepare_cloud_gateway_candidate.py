"""Assemble an offline gateway cutover candidate without changing live source."""
import argparse
from pathlib import Path
import shutil

from prepare_cloud_account_candidate import replace_once, ensure_config_fields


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
        config += '\ningress: true\ningress_port: 8099\npanel_admin: true\npanel_title: WhatsApp setup\npanel_icon: mdi:chat\n'
    (output / 'config.yaml').write_text(config)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--setup-panel',action='store_true',help='Build the experimental read-only ingress review profile')
    args = parser.parse_args()
    prepare_gateway(Path(__file__).resolve().parents[1], args.output, setup_panel=args.setup_panel)
