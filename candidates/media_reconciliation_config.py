"""Protected exact-job archive read configuration; does not enable a service."""
from dataclasses import dataclass
import json
import re

from media_config import _load_media_config
from media_controller import MediaGrant, AdmittedMediaGrant
from media_ledger import TransferError, identifier
from media_rpc import unique_object


@dataclass(frozen=True, repr=False)
class ArchiveConfiguration:
    job: str
    approval: str
    grant: MediaGrant
    read_starts: int
    read_expires: int


def parse_archive_config(raw, account):
    try:
        if type(raw) is not bytes or not 0 < len(raw) <= 16384:
            raise ValueError()
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if type(value) is not dict or set(value) != {'version', 'job', 'approval', 'grant', 'read_starts', 'read_expires'}:
            raise ValueError()
        if type(value['version']) is not int or value['version'] != 1 or type(value['grant']) is not dict:
            raise ValueError()
        if type(value['job']) is not str or not re.fullmatch(r'media_[a-f0-9]{32}', value['job']):
            raise ValueError()
        identifier(value['approval'])
        grant = AdmittedMediaGrant(**value['grant'])
        starts, expires = value['read_starts'], value['read_expires']
        if (grant.account != account or grant.size <= 0
                or not 0 <= grant.starts < grant.expires <= 253402300799
                or type(starts) is not int or type(expires) is not int
                or not 0 <= starts < expires <= 253402300799 or expires-starts > 3600):
            raise ValueError()
        return ArchiveConfiguration(value['job'], value['approval'], grant, starts, expires)
    except (ValueError, TypeError, KeyError, RecursionError, UnicodeError):
        raise TransferError('Invalid archive reconciliation configuration') from None


def load_archive_config(directory, account):
    return _load_media_config(directory, account, parse_archive_config, filename='archive.json')
