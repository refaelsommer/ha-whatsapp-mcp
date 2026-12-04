"""Disabled-by-default exact-job archive read provisioning; no send permissions."""
import os
from pathlib import Path
import secrets
import time

from media_provision import MediaOwner, recover_media_socket
from media_reconciliation_config import parse_archive_config


def configure_archive(options, data_dir, account, owner, uid, gid, env, clock=time.time):
    env['HA_DOT_ARCHIVE_ENABLED'] = 'false'
    if options.get('cloud_archive_enabled', False) is not True:
        return False
    try:
        if not isinstance(owner, MediaOwner) or owner.fd is None or env.get('HA_DOT_MEDIA_ENABLED') != 'true':
            raise ValueError()
        value = options.get('cloud_archive_config', '')
        if type(value) is not str:
            raise ValueError()
        raw = value.encode('utf-8')
        config = parse_archive_config(raw, account)
        if not config.read_starts <= clock() < config.read_expires:
            raise ValueError()
        directory = Path(data_dir)/'cloud-media'
        root = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fchmod(root, 0o700); os.fchown(root, uid, gid)
            recover_media_socket(directory/'archive.sock', uid)
            name = '.archive-config-'+secrets.token_hex(16)
            fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=root)
            try:
                with os.fdopen(fd, 'wb') as output:
                    os.fchown(output.fileno(), uid, gid)
                    output.write(raw); output.flush(); os.fsync(output.fileno())
                os.replace(name, 'archive.json', src_dir_fd=root, dst_dir_fd=root)
                os.fsync(root)
            finally:
                try: os.unlink(name, dir_fd=root)
                except FileNotFoundError: pass
        finally:
            os.close(root)
    except (ValueError, TypeError, OSError, RecursionError):
        print('Archive reconciliation disabled: protected read configuration unavailable.', flush=True)
        return False
    env['HA_DOT_ARCHIVE_ENABLED'] = 'true'
    return True
