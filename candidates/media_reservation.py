"""Reserve blocks for an already-private payload descriptor; no named files."""
import os
import sys


def reserve_payload(stream, size):
    if size == 0:
        return
    if hasattr(os, 'posix_fallocate'):
        os.posix_fallocate(stream.fileno(), 0, size)
    elif sys.platform == 'darwin':
        # Darwin SDK sys/fcntl.h: fstore_t = uint32 flags, int posmode,
        # off_t offset/length/bytesalloc. F_ALLOCATEALL is all-or-none.
        import fcntl
        import struct
        request = struct.pack('@Iiqqq', 4, 3, 0, size, 0)
        result = fcntl.fcntl(stream.fileno(), 42, request)  # F_PREALLOCATE
        if struct.unpack('@Iiqqq', result)[4] < size:
            raise OSError('Payload reservation unavailable')
        os.ftruncate(stream.fileno(), size)
    else:
        raise OSError('Payload reservation unsupported')
    # A successful API result must represent real allocated blocks, not merely
    # a sparse logical length. Filesystems without this evidence fail closed.
    info = os.fstat(stream.fileno())
    if info.st_size != size or getattr(info, 'st_blocks', 0)*512 < size:
        raise OSError('Payload reservation unavailable')
