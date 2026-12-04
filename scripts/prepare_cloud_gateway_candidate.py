"""Assemble an offline gateway cutover candidate without changing live source."""
import argparse
from pathlib import Path
import shutil

from prepare_cloud_account_candidate import replace_once, ensure_config_fields


def prepare_gateway(repo, output):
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
    (output / 'config.yaml').write_text(config)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    prepare_gateway(Path(__file__).resolve().parents[1], args.output)
