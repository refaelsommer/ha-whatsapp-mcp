"""Prepare an account's media scratch space as its own UID before native startup."""
from contextlib import closing
import os
import re
import sqlite3
import stat
import sys
from pathlib import Path


def paired_self(database):
    # Run under the isolated worker UID. Only the paired device identity is needed.
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        if db.execute("SELECT type FROM sqlite_schema WHERE name='whatsmeow_device'").fetchall() != [('table',)]:
            raise ValueError('Missing paired device identity')
        devices = db.execute('SELECT jid FROM whatsmeow_device LIMIT 2').fetchall()
    if len(devices) != 1 or not isinstance(devices[0][0], str):
        raise ValueError('Expected one paired device')
    jid = re.fullmatch(r'([0-9]+)(?::[0-9]+)?@s\.whatsapp\.net', devices[0][0])
    if not jid:
        raise ValueError('Invalid paired device identity')
    return jid[1] + '@s.whatsapp.net'


def verify_self_fixture(database, expected):
    if paired_self(database) != expected:
        raise ValueError('Self fixture does not match paired device')


def main():
    if sys.argv[1:] == ['--paired-label']:
        database = Path('whatsapp.db').resolve()
        paired_self(database)
        with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('PRAGMA trusted_schema=OFF')
            if 'push_name' in {row[1] for row in db.execute('PRAGMA table_info(whatsmeow_device)')}:
                print(db.execute('SELECT substr(push_name,1,64) FROM whatsmeow_device LIMIT 1').fetchone()[0] or '')
        return
    if sys.argv[1:] == ['--paired-self']:
        print(paired_self(Path('whatsapp.db').resolve()))
        return
    if sys.argv[1:] == ['--check-unpaired']:
        if not Path('whatsapp.db').exists():
            sys.exit(0 if not any(Path('.').glob('whatsapp.db*')) else 1)
        with closing(sqlite3.connect('file:whatsapp.db?mode=ro', uri=True)) as db:
            db.execute('PRAGMA trusted_schema=OFF')
            for table in ('whatsmeow_device', 'messages', 'chats'):
                if db.execute(f'SELECT 1 FROM {table} LIMIT 1').fetchone():
                    sys.exit(1)
        return
    if 'HA_DOT_SELF_FIXTURE_JID' in os.environ:
        verify_self_fixture(Path('whatsapp.db').resolve(), os.environ['HA_DOT_SELF_FIXTURE_JID'])
    directory = Path(os.environ['TMPDIR'])
    directory.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError('Invalid worker scratch directory')
        for name in os.listdir(fd):
            if name.startswith(('wa-upload-', 'wa-media-')):
                entry = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if stat.S_ISREG(entry.st_mode):
                    os.unlink(name, dir_fd=fd)
    finally:
        os.close(fd)
    os.execv(sys.argv[1], sys.argv[1:])


if __name__ == '__main__':
    main()
