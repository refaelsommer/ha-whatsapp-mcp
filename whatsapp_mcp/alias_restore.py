"""Stage a reviewed legacy watch registry before activating its replacement."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

from slack_signal import parse_watches


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('Duplicate key')
    return obj


def stage_aliases(source, staging, reference, manifest):
    if (reference not in ('person-a', 'person-b') or not isinstance(manifest, dict)
            or set(manifest) != {'reference', 'sha256', 'watches'}
            or manifest['reference'] != reference or not isinstance(manifest['watches'], dict)):
        raise ValueError('Invalid alias migration manifest')
    with os.fdopen(os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as original:
        if not stat.S_ISREG(os.fstat(original.fileno()).st_mode):
            raise ValueError('Regular backup file required')
        raw = original.read()
    if hashlib.sha256(raw).hexdigest() != manifest['sha256']:
        raise ValueError('Registry digest mismatch')
    manual = parse_watches('', json.dumps(manifest['watches']))
    automatic = parse_watches('', json.dumps(json.loads(raw, object_pairs_hook=unique)), limit=None)
    manual_by_chat = {chat: alias for alias, chat in manual.items()}
    for alias, chat in automatic.items():
        if manual.get(alias, chat) != chat or manual_by_chat.get(chat, alias) != alias:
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
        fd = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    return destination


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', choices=('person-a', 'person-b'))
    parser.add_argument('source', type=Path)
    args = parser.parse_args()
    try:
        stage_aliases(args.source, '/data/session-staging', args.reference,
                      json.load(sys.stdin, object_pairs_hook=unique))
    except (OSError, ValueError, TypeError):
        parser.exit(1, 'Alias staging failed. Review the account, backup and manual watches.\n')
    print('Alias registry staged for ' + args.reference)
