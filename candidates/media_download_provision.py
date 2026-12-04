"""Disabled-by-default HA download approval provisioning; no recipient changes."""
from datetime import datetime
import json
import os
from pathlib import Path
import re
import secrets

from media_rpc import unique_object


def validate_download_config(raw, account):
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 16384:
        raise ValueError('Invalid download configuration')
    value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object,
                       parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    if (type(value) is not dict or set(value) != {'version', 'grant'}
            or type(value['version']) is not int or value['version'] != 1):
        raise ValueError()
    grant = value['grant']
    fields = {'account', 'approval', 'chat_jid', 'message_id', 'max_bytes',
              'expected_sha256', 'starts_at', 'expires_at'}
    if type(grant) is not dict or set(grant) != fields or grant['account'] != account:
        raise ValueError()
    for key in ('account', 'approval', 'message_id'):
        if not isinstance(grant[key], str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', grant[key]):
            raise ValueError()
    if (not isinstance(grant['chat_jid'], str)
            or not re.fullmatch(r'[0-9]+(?:-[0-9]+)?@(s\.whatsapp\.net|g\.us)', grant['chat_jid'])
            or type(grant['max_bytes']) is not int or not 0 < grant['max_bytes'] <= 800*1024*1024
            or not isinstance(grant['expected_sha256'], str)
            or not re.fullmatch(r'(?:[a-f0-9]{64})?', grant['expected_sha256'])):
        raise ValueError()
    times = []
    for key in ('starts_at', 'expires_at'):
        text = grant[key]
        if not isinstance(text, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})', text):
            raise ValueError()
        times.append(datetime.fromisoformat(text.replace('Z', '+00:00')))
    if not 0 < (times[1]-times[0]).total_seconds() <= 3600:
        raise ValueError()
    return value


def configure_download(options, data_dir, account, cloud_ready, uid, gid, env):
    """Return cloud readiness. An invalid requested download disables cloud too.

    Go independently revalidates the protected file and full catalog before mount.
    No write permission is required or granted by this read-only source approval.
    """
    env['HA_DOT_DOWNLOAD_ENABLED'] = 'false'
    if options.get('cloud_download_enabled', False) is not True:
        return cloud_ready
    try:
        if not cloud_ready:
            raise ValueError()
        value = options.get('cloud_download_config', '')
        if not isinstance(value, str):
            raise ValueError()
        raw = value.encode('utf-8')
        validate_download_config(raw, account)
        directory = Path(data_dir)/'cloud-download'
        directory.mkdir(mode=0o700, exist_ok=True)
        root = os.open(directory, os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            os.fchmod(root, 0o700); os.fchown(root, uid, gid)
            name = '.download-config-'+secrets.token_hex(16)
            fd = os.open(name, os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW, 0o600, dir_fd=root)
            try:
                with os.fdopen(fd, 'wb') as output:
                    os.fchown(output.fileno(), uid, gid)
                    output.write(raw); output.flush(); os.fsync(output.fileno())
                os.replace(name, 'download.json', src_dir_fd=root, dst_dir_fd=root)
                os.fsync(root)
            finally:
                try: os.unlink(name, dir_fd=root)
                except FileNotFoundError: pass
        finally:
            os.close(root)
    except (ValueError, TypeError, KeyError, OSError, RecursionError, OverflowError):
        env['HA_DOT_CLOUD_ENABLED'] = 'false'
        print('Cloud endpoint disabled: requested download configuration unavailable.', flush=True)
        return False
    env['HA_DOT_DOWNLOAD_ENABLED'] = 'true'
    return True
