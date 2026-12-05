"""Prepare an account's media scratch space as its own UID before native startup."""
import os
import stat
import sys
from pathlib import Path


def main():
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
