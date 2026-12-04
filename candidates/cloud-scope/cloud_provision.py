"""HA startup provisioning for the offline cloud endpoint candidate."""
import json
import os
import re
import secrets


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate policy key')
        result[key] = value
    return result


def configure_cloud(options, data_dir, account, legacy_token, uid, gid, env):
    """Fail closed without changing existing send/recipient or tunnel settings.

    Called before the Go child starts. Account comes from the built app identity,
    not HA's display label or the manifest. Go validates the actual build/catalog.
    """
    env['HA_DOT_CLOUD_ENABLED'] = 'false'
    env['HA_DOT_AUTHORIZATION_STATUS'] = 'false'
    for flag in ('GROUP_ADMIN', 'INVITE_LINKS', 'STATUS'):
        env['HA_DOT_CLOUD_' + flag] = 'false'
    env['HA_DOT_CLOUD_ACCOUNT'] = account
    if options.get('cloud_endpoint_enabled', False) is not True:
        return False
    try:
        token = options.get('cloud_endpoint_token', '')
        policy = options.get('cloud_endpoint_policy', '')
        if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{32,512}', token) or token == legacy_token:
            raise ValueError()
        if not isinstance(policy, str) or not 0 < len(policy.encode('utf-8')) <= 65536:
            raise ValueError()
        manifest = json.loads(policy, object_pairs_hook=_unique_object)
        if not isinstance(manifest, dict) or manifest.get('account') != account:
            raise ValueError()
        directory = data_dir / 'cloud'
        directory.mkdir(mode=0o700, exist_ok=True)
        directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fchmod(directory_fd, 0o700)
            os.fchown(directory_fd, uid, gid)
            for name, content in (('token', token), ('policy.json', policy)):
                temporary = '.provision-' + secrets.token_hex(16)
                fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory_fd)
                try:
                    with os.fdopen(fd, 'w', encoding='utf-8') as output:
                        os.fchown(output.fileno(), uid, gid)
                        output.write(content)
                        output.flush()
                        os.fsync(output.fileno())
                    os.replace(temporary, name, src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
                finally:
                    try:
                        os.unlink(temporary, dir_fd=directory_fd)
                    except FileNotFoundError:
                        pass
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except (ValueError, TypeError, OSError, RecursionError):
        # Do not echo exception messages: they can include paths or policy values.
        print('Cloud endpoint disabled: protected configuration could not be provisioned.', flush=True)
        return False
    env['HA_DOT_CLOUD_ENABLED'] = 'true'
    env['HA_DOT_AUTHORIZATION_STATUS'] = 'true' if options.get('cloud_authorization_status_enabled') is True else 'false'
    for flag in ('GROUP_ADMIN', 'INVITE_LINKS', 'STATUS'):
        env['HA_DOT_CLOUD_' + flag] = 'true' if options.get('cloud_' + flag.lower() + '_enabled') is True else 'false'
    return True


def cloud_nginx_location(enabled):
    if not enabled:
        return ''
    return '''        location = /cloud/mcp {
            proxy_pass http://127.0.0.1:8080;
            proxy_http_version 1.1;
            proxy_set_header Host 127.0.0.1:8080;
            proxy_set_header Connection "";
            proxy_buffering off;
            proxy_request_buffering off;
            proxy_read_timeout 60s;
            proxy_send_timeout 60s;
            send_timeout 60s;
        }
'''
