"""Read-only, metadata-only Linux container payload audit. Run after jobs finish.

Pass every actual Nginx client/proxy temp directory (from nginx -V/config).
No payload, token, database, filename or process-command contents are emitted.
A clean report covers these storage paths/descriptors at this instant only.
"""
import argparse
import json
import os
import re
from pathlib import Path
import stat


def audit(root=Path('/'), proc=Path('/proc'), proxy_dirs=(), account=None):
    result = {'scope': 'account_container_point_in_time', 'named_payloads': 0,
              'open_payload_descriptors': 0, 'unique_payload_files': 0, 'payload_bytes': 0,
              'inspection_errors': 0, 'proxy_paths_supplied': len(proxy_dirs),
              'processes_inspected': 0, 'processes_disappeared': 0,
              'descriptors_disappeared': 0}
    media = root / 'data/cloud-media'
    temporary_dirs = [root / 'tmp', root / 'data/store/media-tmp']
    if account is not None:
        if not isinstance(account, str) or not re.fullmatch(r'person-[a-j]', account):
            raise ValueError('Unknown shared app account slot')
        result['scope'] = 'shared_app_account_point_in_time'
        media = root / 'data/account-config' / account / 'cloud-media'
        temporary_dirs = [root / 'tmp', root / 'data/workers' / account / 'media-tmp']
    proxies = [root / str(p).lstrip('/') for p in proxy_dirs]
    # Configuration and durable metadata are intentionally retained, never read.
    metadata_files = {'media.json','archive.json','supervisor.lock','ledger/owner.lock',
                      'ledger/media.sqlite3','ledger/media.sqlite3-wal',
                      'ledger/media.sqlite3-shm','ledger/media.sqlite3-journal'}
    metadata_files.update({'drive.json', 'drive-jobs.sqlite', 'drive-jobs.sqlite-wal',
                           'drive-jobs.sqlite-shm', 'drive-jobs.sqlite-journal'})
    metadata_sockets = {'provider.sock','rpc.sock','archive.sock'}

    observed_files = set()

    def count_bytes_once(info):
        # One payload can have a pathname and multiple live descriptors. Count
        # the underlying inode once; descriptor counts still show open handles.
        identity = (info.st_dev, info.st_ino)
        if identity not in observed_files:
            observed_files.add(identity)
            result['unique_payload_files'] += 1
            result['payload_bytes'] += info.st_size

    def regular_count(path, *, media_scope=False):
        try:
            info = path.lstat()
            if media_scope:
                relative=path.relative_to(media).as_posix()
                if relative in metadata_files:
                    if not stat.S_ISREG(info.st_mode):result['inspection_errors']+=1
                    return
                if relative in metadata_sockets:
                    if not stat.S_ISSOCK(info.st_mode):result['inspection_errors']+=1
                    return
            if stat.S_ISREG(info.st_mode):
                result['named_payloads'] += 1
                count_bytes_once(info)
            elif stat.S_ISLNK(info.st_mode):
                result['inspection_errors'] += 1
            elif stat.S_ISDIR(info.st_mode):
                for child in path.iterdir():
                    regular_count(child,media_scope=media_scope)
            else:result['inspection_errors']+=1
        except OSError:
            result['inspection_errors'] += 1

    for directory in [media, *temporary_dirs]:
        try:
            if not stat.S_ISDIR(directory.lstat().st_mode):
                result['inspection_errors'] += 1
                continue
            children = list(directory.iterdir())
        except FileNotFoundError:
            result['inspection_errors'] += 1
            continue
        except OSError:
            result['inspection_errors'] += 1
            continue
        for child in children:
            if directory == media:
                regular_count(child,media_scope=True)
            elif child.name.startswith(('wa-media-', 'wa-upload-')):
                regular_count(child)
    for directory in proxies:
        # regular_count uses lstat and refuses symlinks instead of following an
        # alternate tree that could produce a misleading clean result.
        try:
            if not stat.S_ISDIR(directory.lstat().st_mode):
                result['inspection_errors'] += 1
                continue
        except OSError:
            result['inspection_errors'] += 1
            continue
        regular_count(directory)

    def is_payload(target):
        clean = target.removesuffix(' (deleted)')
        path = Path(clean)
        if media in path.parents and path.relative_to(media).as_posix() not in metadata_files:
            return True
        for directory in temporary_dirs:
            if directory in path.parents and path.relative_to(directory).parts[0].startswith(('wa-media-', 'wa-upload-')):
                return True
        return any(path == p or p in path.parents for p in proxies)

    try:
        processes = [p for p in proc.iterdir() if p.name.isdecimal()]
        if not processes:
            result['inspection_errors'] += 1
    except OSError:
        processes = []
        result['inspection_errors'] += 1
    for process in processes:
        try:
            descriptors = list((process / 'fd').iterdir())
        except FileNotFoundError:
            # A missing fd directory on an existing process is not evidence of
            # zero handles (for example, a terminated leader with live threads).
            try:
                process.lstat()
            except FileNotFoundError:
                result['processes_disappeared'] += 1
            except OSError:
                result['inspection_errors'] += 1
            else:
                result['inspection_errors'] += 1
            continue
        except OSError:
            result['inspection_errors'] += 1
            continue
        result['processes_inspected'] += 1
        for descriptor in descriptors:
            try:
                target = os.readlink(descriptor)
                if is_payload(target):
                    result['open_payload_descriptors'] += 1
                    count_bytes_once(descriptor.stat())
            except FileNotFoundError:
                # Includes the temporary descriptor used to enumerate this
                # process's own fd directory; do not call it a payload leak.
                result['descriptors_disappeared'] += 1
                continue
            except OSError:
                result['inspection_errors'] += 1
    if not result['processes_inspected']:
        result['inspection_errors'] += 1
    result['result'] = ('inconclusive' if result['inspection_errors'] or not proxies
                        else 'payload_present' if result['named_payloads'] or result['open_payload_descriptors']
                        else 'clean')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--proxy-dir', action='append', required=True, type=Path)
    parser.add_argument('--account', choices=['person-' + c for c in 'abcdefghij'],
                        help='Inspect this worker in the shared app layout')
    args = parser.parse_args()
    if any(not p.is_absolute() or '..' in p.parts for p in args.proxy_dir):
        parser.error('proxy directories must be absolute normalized paths')
    report = audit(proxy_dirs=args.proxy_dir, account=args.account)
    print(json.dumps(report, sort_keys=True))
    raise SystemExit(0 if report['result'] == 'clean' else 2)
