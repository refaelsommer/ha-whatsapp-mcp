"""Prepare an account's media scratch space as its own UID before native startup."""
import os
import stat
import sys
from pathlib import Path


def main():
    if sys.argv[1:] == ['--check-unpaired']:
        import sqlite3
        if not Path('whatsapp.db').exists():
            sys.exit(0 if not any(Path('.').glob('whatsapp.db*')) else 1)
        with sqlite3.connect('file:whatsapp.db?mode=ro', uri=True) as db:
            db.execute('PRAGMA trusted_schema=OFF')
            for table in ('whatsmeow_device', 'messages', 'chats'):
                if db.execute(f'SELECT 1 FROM {table} LIMIT 1').fetchone():
                    sys.exit(1)
        return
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
