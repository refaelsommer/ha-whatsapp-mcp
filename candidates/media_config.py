"""Strict private media configuration loader; never reads arbitrary tool paths."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import stat

from media_controller import MediaGrant
from media_ledger import TransferError
from media_rpc import unique_object


@dataclass(frozen=True, repr=False)
class MediaConfiguration:
    grant: MediaGrant
    quota: int
    reserve: int


def parse_media_config(raw, account):
    try:
        if not isinstance(raw, bytes) or not 0 < len(raw) <= 16384:
            raise ValueError()
        value = json.loads(raw, object_pairs_hook=unique_object,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if type(value) is not dict or set(value) != {'version', 'grant', 'quota', 'reserve'}:
            raise ValueError()
        if type(value['version']) is not int or value['version'] != 1 or type(value['grant']) is not dict:
            raise ValueError()
        grant = MediaGrant(**value['grant'])
        quota, reserve = value['quota'], value['reserve']
        if (grant.account != account or grant.size <= 0
                or type(quota) is not int or not grant.size <= quota <= 2_000_000_000
                or type(reserve) is not int or not 64*1024*1024 <= reserve <= 2_000_000_000):
            raise ValueError()
        return MediaConfiguration(grant, quota, reserve)
    except (ValueError, TypeError, KeyError, RecursionError):
        raise TransferError('Invalid media configuration') from None


def load_media_config(directory, account):
    """Read only media.json through an owner-only directory descriptor."""
    root = fd = None
    try:
        root = os.open(Path(directory), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        info = os.fstat(root)
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise ValueError()
        fd = os.open('media.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root)
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or not 0 < info.st_size <= 16384):
            raise ValueError()
        raw = os.read(fd, 16385)
        return parse_media_config(raw, account)
    except (OSError, ValueError, TypeError):
        raise TransferError('Media configuration unavailable') from None
    finally:
        if fd is not None: os.close(fd)
        if root is not None: os.close(root)
