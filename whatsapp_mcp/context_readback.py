"""HA-owned read proof for an immutable, selected SQLite file. No connector input."""
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys

from runtime_config import CONTEXT_PHASE_SECONDS
from context_transport import file_stamp


def frozen_stamp(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('Invalid selection')
    for suffix in ('-wal','-journal'):
        extra = path.with_name(path.name+suffix)
        if extra.is_symlink() or (extra.exists() and extra.stat().st_size):
            raise ValueError('Mutable selection')
    return file_stamp(path.stat())


def cold_read(path,expected):
    """Return a local file identity only after a clean interpreter consumed the selected file."""
    before = frozen_stamp(path)
    try:
        result = subprocess.run([sys.executable,'-E','-s','-B',str(Path(__file__).resolve()),str(path.resolve())],
                                stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                env={},timeout=CONTEXT_PHASE_SECONDS,check=True)
    except (OSError,subprocess.SubprocessError):
        raise ValueError('Managed selection could not be verified') from None
    if result.stdout!=expected.encode('ascii') or frozen_stamp(path)!=before:
        raise ValueError('Managed selection changed')
    return before


def read_file(path):
    from context_service import read_rows
    from context_handoff import check_file
    before = frozen_stamp(path)
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA query_only=ON')
        opened = Path(db.execute('PRAGMA database_list').fetchone()[2])
        if frozen_stamp(opened)!=before or db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
            raise ValueError('Invalid selected file')
        for account,chat in db.execute('SELECT account,chat_id FROM chats'):
            read_rows(db,account,chat,None,full=True)
        digest = check_file(opened)['sha256']
        if frozen_stamp(opened)!=before:
            raise ValueError('Selection changed during read')
        return digest


if __name__=='__main__':
    sys.stdout.write(read_file(Path(sys.argv[1])))
