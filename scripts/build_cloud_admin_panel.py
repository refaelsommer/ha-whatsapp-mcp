"""Build an offline HA custom-panel review bundle; never install or contact HA."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ROLES = ('person-a', 'person-b', 'gateway')
IDENTIFIER = re.compile(r'[A-Za-z0-9_-]{1,128}\Z')


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate key')
        result[key] = value
    return result


def frontend_modules():
    """Return one deterministic frontend revision shared by both package builders."""
    modules = {name: (ROOT / 'candidates/setup-admin' / name).read_bytes()
               for name in ('panel.mjs', 'supervisor-read.mjs', 'coordinator.mjs', 'maintenance-panel.mjs')}
    revision = hashlib.sha256(b''.join(name.encode() + b'\0' + data for name, data in sorted(modules.items()))).hexdigest()
    return revision, modules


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
    if len({b['slug'] for b in bindings.values()}) != 3:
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
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(files.items()):
            entry = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            entry.external_attr = 0o100644 << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, data)
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, help='New local ZIP path; must not exist')
    args = parser.parse_args()
    try:
        data = build(sys.stdin.buffer.read(4097))
        # Exclusive creation preserves existing artifacts, including symlinks.
        import os
        fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as target:
            target.write(data)
        print('Read-only review bundle prepared; not installed.')
        return 0
    except Exception:
        print('Bundle unavailable; verify bindings and a new output path.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
