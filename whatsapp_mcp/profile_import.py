"""Translate private legacy settings into an account-bound replacement profile."""
import json
import re

from policy_restore import rebind_policy
from watch_registry import parse_watches
from worker_policy import parse_profiles


def recipient_jid(value):
    value = value.strip()
    if '@' in value:
        return value
    # Match the native ParseRecipient/NormalizePhone international-number rules.
    number = value.translate(str.maketrans('', '', ' -.()'))
    if not re.fullmatch(r'(?:\+|00)[1-9][0-9]{6,14}', number):
        raise ValueError('Invalid international recipient')
    return number.removeprefix('+').removeprefix('00') + '@s.whatsapp.net'


def import_profile(options, reference, *, backup_sha256, previous_revision, replacement_revision, replacement_catalog):
    if options.get('cloud_endpoint_enabled') is not True or options.get('cloud_download_enabled'):
        raise ValueError('Unsupported legacy cloud configuration')
    policy = rebind_policy(options['cloud_endpoint_policy'].encode(), reference, backup_sha256,
                           previous_revision, replacement_revision, replacement_catalog)
    profile = dict(token=options['cloud_endpoint_token'], policy=policy.decode())
    for flag in ('cloud_read_identity', 'cloud_write_preflight'):
        profile[flag] = options.get(flag, False)
    if options.get('allow_send') is True:
        recipients = options['allowed_recipients'].split(',')
        profile['send_recipients'] = [recipient_jid(r) for r in recipients]
    if options.get('cloud_media_enabled') is True:
        media = dict(config=json.loads(options['cloud_media_config']))
        if options.get('cloud_drive_config'):
            media['drive'] = json.loads(options['cloud_drive_config'])
        profile['media'] = media
    if options.get('slack_webhook') or options.get('slack_bot_token'):
        profile['signal'] = dict(label=options['account_label'], invocation_names=options['invocation_names'],
            watches=parse_watches(options.get('slack_watch_chat', '').strip(), options.get('slack_watch_chats', '').strip()),
            webhook=options.get('slack_webhook',''), bot_token=options.get('slack_bot_token',''),
            channel=options.get('slack_channel',''))
    return parse_profiles(json.dumps({reference:profile}))[reference]
