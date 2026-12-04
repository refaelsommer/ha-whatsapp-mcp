"""Assemble isolated A/B build contexts; never edits release source or HA.

The revision must be the checked-out reviewed project commit, provided by CI.
Build contexts contain source only; no runtime credentials or approval manifest.
"""
import argparse
from pathlib import Path
import re
import shutil


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError('Candidate source anchor changed; review integration')
    return text.replace(old, new, 1)


def prepare(repo, output, account, revision):
    if account not in ('a', 'b') or not re.fullmatch(r'[a-f0-9]{40}', revision):
        raise ValueError('Invalid candidate build identity')
    source = repo / ('whatsapp_mcp_refael' if account == 'a' else 'whatsapp_mcp_ortal')
    if output.exists():
        raise ValueError('Candidate output must not already exist')
    shutil.copytree(source, output, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    candidate = repo / 'candidates' / 'cloud-scope'
    go_dir = output / 'cloud_scope'
    go_dir.mkdir()
    for path in candidate.glob('*.go'):
        if not path.name.endswith('_test.go'):
            shutil.copy(path, go_dir / path.name)
    shutil.copy(candidate / 'main.patch', output / 'cloud-main.patch')
    shutil.copy(candidate / 'cloud_provision.py', output / 'cloud_provision.py')
    dockerfile = (output / 'Dockerfile').read_text()
    dockerfile = replace_once(dockerfile, 'WORKDIR /src', 'ARG CLOUD_BUILD_REVISION=' + revision + '\nWORKDIR /src')
    dockerfile = replace_once(dockerfile, 'RUN patch -p1 < /tmp/media-stream.patch',
        'COPY cloud_scope/ /src/internal/mcpserver/\nCOPY cloud-main.patch /tmp/cloud-main.patch\nRUN patch -p1 < /tmp/media-stream.patch')
    dockerfile = replace_once(dockerfile, ' && rm /tmp/cloud-write-preflight.patch',
        ' && patch -p1 < /tmp/cloud-main.patch \\\n && rm /tmp/cloud-main.patch /tmp/cloud-write-preflight.patch')
    dockerfile = replace_once(dockerfile, '-X main.version=0.6.1-ha-${APP_VERSION}',
        '-X main.version=0.6.1-ha-${APP_VERSION} -X github.com/StephanMeijer/whatsapp-mcp/internal/mcpserver.CloudBuildRevision=${CLOUD_BUILD_REVISION}')
    dockerfile = replace_once(dockerfile, 'COPY run.py /run.py', 'COPY cloud_provision.py /cloud_provision.py\nCOPY run.py /run.py')
    (output / 'Dockerfile').write_text(dockerfile)
    entrypoint = (output / 'run.py').read_text()
    entrypoint = replace_once(entrypoint, 'from slack_signal import run as run_slack_signal',
        'from slack_signal import run as run_slack_signal\nfrom cloud_provision import configure_cloud, cloud_nginx_location')
    entrypoint = replace_once(entrypoint, '    # Local event datagrams',
        f"    cloud_ready = configure_cloud(cfg, DATA, 'person-{account}', token, UID, GID, env)\n    # Local event datagrams")
    entrypoint = replace_once(entrypoint, '""")\n        subprocess.run(["nginx", "-t"',
        '''""".replace("        location / { return 404; }", cloud_nginx_location(cloud_ready) + "        location / { return 404; }"))
        subprocess.run(["nginx", "-t"''')
    compile(entrypoint, str(output / 'run.py'), 'exec')
    (output / 'run.py').write_text(entrypoint)
    config = (output / 'config.yaml').read_text()
    config = replace_once(config, 'options:\n', 'options:\n  cloud_endpoint_enabled: false\n  cloud_endpoint_token: ""\n  cloud_endpoint_policy: ""\n')
    config = replace_once(config, 'schema:\n', 'schema:\n  cloud_endpoint_enabled: bool?\n  cloud_endpoint_token: password?\n  cloud_endpoint_policy: str?\n')
    (output / 'config.yaml').write_text(config)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--account', choices=['a', 'b'], required=True)
    parser.add_argument('--revision', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    prepare(Path(__file__).resolve().parents[1], args.output, args.account, args.revision)
