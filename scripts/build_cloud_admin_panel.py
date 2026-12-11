"""Build an offline HA custom-panel review bundle; never install or contact HA."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

from bundle_archive import archive_bytes, write_new_bundle
from cloud_artifact_check import COMPONENTS as ROLES, unique_pairs
from cloud_frontend_assets import MODULES, frontend_revision

ROOT = Path(__file__).resolve().parents[1]
IDENTIFIER = re.compile(r'[A-Za-z0-9_-]{1,128}\Z')


def frontend_modules():
    """Return one deterministic frontend revision shared by both package builders."""
    modules = {name: (ROOT / 'candidates/setup-admin' / name).read_bytes()
               for name in MODULES}
    return frontend_revision(modules), modules


def build(raw):
    if not 0 < len(raw) <= 4096:
        raise ValueError('Invalid bindings')
    bindings = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_pairs)
    if type(bindings) is not dict or set(bindings) != set(ROLES):
        raise ValueError('Invalid bindings')
    for binding in bindings.values():
        if (type(binding) is not dict or set(binding) != {'slug', 'repository'}
                or any(type(v) is not str or not IDENTIFIER.fullmatch(v) for v in binding.values())):
            raise ValueError('Invalid bindings')
    if len({b['slug'] for b in bindings.values()}) != len(ROLES):
        raise ValueError('Repeated slug')
    # Share the exact same reviewed modules and revision with the integration.
    revision,modules = frontend_modules()
    prefix = 'www/whatsapp-cloud-review/' + revision
    files = {prefix + '/' + name: data for name, data in modules.items()}
    config = {'panel_custom': [{'name': 'wa-cloud-setup-review',
        'sidebar_title': 'WhatsApp cloud setup', 'sidebar_icon': 'mdi:whatsapp',
        'url_path': 'whatsapp-cloud-review', 'require_admin': True,
        'module_url': '/local/whatsapp-cloud-review/' + revision + '/panel.mjs',
        'config': {'bindings': bindings}}]}
    # JSON is valid YAML. This is a merge snippet, never a replacement config.
    files['configuration-snippet.yaml'] = (json.dumps(config, indent=2, sort_keys=True) + '\n').encode()
    manifest = {'schema_version': 1, 'mode': 'read_only_review', 'installed': False,
        'execution_authorized': False, 'module_revision': revision,
        'sha256': {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}}
    files['manifest.json'] = (json.dumps(manifest, indent=2, sort_keys=True) + '\n').encode()
    return archive_bytes(files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, help='New local ZIP path; must not exist')
    args = parser.parse_args()
    try:
        data = build(sys.stdin.buffer.read(4097))
        write_new_bundle(args.output, data)
        print('Read-only review bundle prepared; not installed.')
        return 0
    except Exception:
        print('Bundle unavailable; verify bindings and a new output path.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
