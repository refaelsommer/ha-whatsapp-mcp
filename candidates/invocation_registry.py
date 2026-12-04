"""Explicit offline alias-registry migration; no automatic HA activation.

Caller must stop all registry writers and review the source digest first. This
module preserves source bytes, never updates a live backend path, and never
replaces an existing destination (including an incomplete one).
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from cloud_maintenance_gate import MaintenanceError, _id, _evidence

_MAX_BYTES = 8 * 1024 * 1024


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result: raise ValueError()
        result[key] = value
    return result


def _map(raw):
    value = json.loads(raw.decode('utf-8'), object_pairs_hook=_pairs)
    if type(value) is not dict or len(value) > 100000: raise ValueError()
    for alias, chat in value.items():
        if (re.fullmatch(r'[A-Z][A-Z0-9_-]{0,31}', alias) is None or type(chat) is not str
                or re.fullmatch(r'[0-9]+(?:-[0-9]+)?@(?:s\.whatsapp\.net|g\.us)', chat) is None):
            raise ValueError()
    if len(set(value.values())) != len(value): raise ValueError()
    return value


def _directory(path, uid):
    info = path.lstat()
    if (not path.is_absolute() or path != path.resolve(strict=True)
            or not stat.S_ISDIR(info.st_mode) or info.st_uid != uid
            or stat.S_IMODE(info.st_mode) != 0o700): raise ValueError()


def _read(path, owners, maximum=_MAX_BYTES):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid not in owners or info.st_nlink != 1
                or stat.S_IMODE(info.st_mode) != 0o600 or not 0 < info.st_size <= maximum): raise ValueError()
        with os.fdopen(fd, 'rb', closefd=False) as stream: raw = stream.read(maximum+1)
        after = os.fstat(fd)
        if (len(raw) != info.st_size or (after.st_size,after.st_mtime_ns,after.st_ctime_ns)
                != (info.st_size,info.st_mtime_ns,info.st_ctime_ns)): raise ValueError()
        return raw
    finally: os.close(fd)


def _sync(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)


def _write(path, data, uid, gid):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.fchown(fd, uid, gid)
        with os.fdopen(fd, 'wb', closefd=False) as stream:
            stream.write(data); stream.flush(); os.fsync(fd)
    finally: os.close(fd)
    _sync(path.parent)


def migrate_registry(source, destination, account, expected_sha256, uid, gid):
    """Copy an explicitly reviewed stopped-writer snapshot; returns its new path.

    Missing source means an empty map (digest of b'{}'), never an inferred reset.
    Existing source remains unchanged for rollback review. It will become stale
    after new destination writes; rollback must reconcile those mappings first.
    """
    try:
        _id(account); _evidence(expected_sha256)
        if any(type(value) is not int or not 0 <= value <= 2147483647 for value in (uid,gid)): raise ValueError()
        source, root = Path(source), Path(destination)
        # Legacy /data may be root-owned and not 0700. It must still be canonical;
        # the source file itself must be private and owned by root/caller/runtime.
        if not source.is_absolute() or source.parent != source.parent.resolve(strict=True): raise ValueError()
        _directory(root.parent, uid)
        def snapshot():
            try: return _read(source, {os.geteuid(),uid}), False
            except FileNotFoundError:
                if source.is_symlink(): raise ValueError()
                return b'{}', True
        raw, missing = snapshot(); _map(raw)
        digest = hashlib.sha256(raw).hexdigest()
        if digest != expected_sha256: raise ValueError()
        root.mkdir(mode=0o700)
        os.chown(root,uid,gid); _directory(root,uid); _sync(root.parent)
        target = root/'slack-watch-chats.json'
        _write(target, raw, uid, gid)
        # Detect a changed observation, but do not claim this check locks an
        # external writer. Stopped writers remain a required caller condition.
        if snapshot() != (raw,missing): raise ValueError()
        manifest = {'version':1,'account':account,'source_sha256':digest,'source_missing':missing}
        _write(root/'migration.json',json.dumps(manifest,sort_keys=True,separators=(',',':')).encode(),uid,gid)
        return target
    except Exception:
        raise MaintenanceError('Registry migration unavailable; preserve existing state for review') from None


def load_registry(directory, account, *, uid=None):
    """Validate migrated state; trusted root startup may specify runtime UID."""
    try:
        _id(account)
        uid = os.geteuid() if uid is None else uid
        if type(uid) is not int or not 0 <= uid <= 2147483647: raise ValueError()
        if uid != os.geteuid() and os.geteuid() != 0: raise ValueError()
        root = Path(directory); _directory(root,uid)
        manifest = json.loads(_read(root/'migration.json',{uid},4096),object_pairs_hook=_pairs)
        if (type(manifest) is not dict or set(manifest) != {'version','account','source_sha256','source_missing'}
                or type(manifest['version']) is not int or manifest['version'] != 1
                or manifest['account'] != account or type(manifest['source_missing']) is not bool): raise ValueError()
        _evidence(manifest['source_sha256'])
        target = root/'slack-watch-chats.json'; _map(_read(target,{uid}))
        return target
    except Exception:
        raise MaintenanceError('Migrated registry unavailable') from None
