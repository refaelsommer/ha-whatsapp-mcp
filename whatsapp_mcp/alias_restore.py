"""Stage a reviewed legacy watch registry before activating its replacement."""
from runtime_config import LEGACY_SLOTS
import argparse
import hashlib
import json
import os
from pathlib import Path
from backup_files import open_regular_backup, sync_directory
import sys
import tempfile

from slack_signal import parse_watches


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('Duplicate key')
    return obj


def stage_aliases(source, staging, reference, manifest):
    if (reference not in LEGACY_SLOTS or not isinstance(manifest, dict)
            or set(manifest) != {'reference', 'sha256', 'watches'}
            or manifest['reference'] != reference or not isinstance(manifest['watches'], dict)):
        raise ValueError('Invalid alias migration manifest')
    with open_regular_backup(source) as original:
        raw = original.read()
    if hashlib.sha256(raw).hexdigest() != manifest['sha256']:
        raise ValueError('Registry digest mismatch')
    manual = parse_watches('', json.dumps(manifest['watches']))
    automatic = parse_watches('', json.dumps(json.loads(raw, object_pairs_hook=unique)), limit=None)
    # WatchRegistry prefers the manual name when both names identify one chat.
    for alias, chat in automatic.items():
        if manual.get(alias, chat) != chat:
            raise ValueError('Review overlapping manual and registered aliases')
    directory = Path(staging) / reference
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink() or directory.stat().st_mode & 0o077:
        raise ValueError('Private staging directory required')
    destination = directory / 'slack-watch-chats.json'
    with tempfile.NamedTemporaryFile(dir=directory) as temporary:
        temporary.write(raw)
        temporary.flush()
        os.fsync(temporary.fileno())
        os.link(temporary.name, destination)
        sync_directory(directory)
    return destination


def prepare_aliases(root, reference, manifest):
    from accounts import Accounts
    from runtime_config import worker_uid

    if reference not in LEGACY_SLOTS or manifest.get('reference') != reference:
        raise ValueError('Expected matching migration slot')
    if json.loads((root / 'options.json').read_text()).get('reserve_existing_accounts') is not True:
        raise ValueError('Migration slots must be reserved')
    registry = Accounts(root / 'registry', reserve_legacy=True)
    if registry.generation(reference) is not None or reference in registry.deleting():
        raise ValueError('Target slot in use')
    filename = 'slack-watch-chats.json'
    source = root / 'session-staging' / reference / filename
    config = root / 'account-config'
    config.mkdir(mode=0o711, exist_ok=True)
    slot = config / reference
    slot.mkdir(mode=0o700, exist_ok=True)
    if slot.is_symlink() or slot.stat().st_mode & 0o027:
        raise ValueError('Unsafe account directory')
    uid = worker_uid(reference)
    with tempfile.TemporaryDirectory(dir=config) as scratch:
        verified = stage_aliases(source, scratch, reference, manifest)
        os.chown(verified, uid, uid)
        os.link(verified, slot / filename)
        sync_directory(slot)
    return slot / filename


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', choices=LEGACY_SLOTS)
    parser.add_argument('source', type=Path)
    parser.add_argument('--prepare-worker', action='store_true')
    args = parser.parse_args()
    try:
        manifest = json.load(sys.stdin, object_pairs_hook=unique)
        if not isinstance(manifest, dict):
            raise ValueError('Invalid manifest')
        if args.prepare_worker:
            root = Path('/data')
            if args.source != root / 'session-staging' / args.reference / 'slack-watch-chats.json':
                raise ValueError('Expected the staged registry')
            prepare_aliases(root, args.reference, manifest)
        else:
            stage_aliases(args.source, '/data/session-staging', args.reference, manifest)
    except (OSError, ValueError, TypeError):
        parser.exit(1, 'Alias staging failed. Review the account, backup and manual watches.\n')
    print(('Worker aliases prepared for ' if args.prepare_worker else 'Alias registry staged for ') + args.reference)
