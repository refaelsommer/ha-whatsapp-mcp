"""Opt-in synthetic payload-store measurement; no MCP, network or WhatsApp.

Example: python3 tests/integration/measure_media_payload.py --bytes 2000000000
Uses real temporary disk space and bounded chunks, never a whole-file allocation.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'candidates'))
from media_payload import PayloadPool, PayloadError


def fixture(offset, length):
    # Distinct blocks detect range/order errors as well as byte corruption.
    prefix = offset.to_bytes(8, 'big')
    pattern = prefix + bytes(range(256))
    return (pattern * ((length + len(pattern) - 1) // len(pattern)))[:length]


def measure(size, *, reserve_storage=False):
    chunk_size = PayloadPool.MAX_CHUNK
    expected = hashlib.sha256()
    for offset in range(0, size, chunk_size):
        expected.update(fixture(offset, min(chunk_size, size - offset)))
    digest = expected.hexdigest()
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix='wa-synthetic-measure-') as directory:
        pool = PayloadPool(directory, size, reserve_storage=reserve_storage)
        try:
            admitting = time.monotonic()
            pool.begin('person-a', 'synthetic-measure', size, digest, 3600)
            admitted = time.monotonic()
            stream = pool.jobs[('person-a', 'synthetic-measure')]['file']
            reserved_bytes = os.fstat(stream.fileno()).st_blocks*512
            if reserve_storage: assert reserved_bytes >= size
            for offset in range(0, size, chunk_size):
                chunk = fixture(offset, min(chunk_size, size - offset))
                sha = hashlib.sha256(chunk).hexdigest()
                result = pool.upload('person-a', 'synthetic-measure', offset, chunk, sha)
                assert result['received'] == offset + len(chunk)
                if offset == 0 or offset + len(chunk) == size:
                    assert pool.upload('person-a', 'synthetic-measure', offset, chunk, sha) == result
            pool.commit('person-a', 'synthetic-measure')
            uploaded = time.monotonic()
            actual = hashlib.sha256()
            for offset in range(0, size, chunk_size):
                result = pool.download('person-a', 'synthetic-measure', offset)
                data = result['data']
                assert data == fixture(offset, min(chunk_size, size - offset))
                assert result['sha256'] == hashlib.sha256(data).hexdigest()
                assert result['next_offset'] == offset + len(data)
                assert result['eof'] == (offset + len(data) == size)
                actual.update(data)
            assert actual.hexdigest() == digest
            assert list(Path(directory).iterdir()) == []
            pool.release('person-a', 'synthetic-measure')
            pool.release('person-a', 'synthetic-measure')
            assert stream.closed
            try:
                pool.status('person-a', 'synthetic-measure')
            except PayloadError:
                pass
            else:
                raise AssertionError('Released payload remained available')
            assert list(Path(directory).iterdir()) == []
        finally:
            pool.close()
    peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return dict(scope='local_payload_pool_only', platform=platform.system(),
                size=size, chunk_size=chunk_size, sha256=digest,
                reserve_storage=reserve_storage, reserved_bytes_at_admission=reserved_bytes,
                admission_seconds=round(admitted-admitting, 6),
                upload_seconds=round(uploaded-start, 3),
                total_seconds=round(time.monotonic()-start, 3),
                peak_rss_bytes=peak_rss if sys.platform == 'darwin' else peak_rss*1024,
                released=True, named_payloads=0, whatsapp_access=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bytes', type=int, required=True)
    parser.add_argument('--reserve-storage', action='store_true', help='Measure v2 filesystem-backed reservation')
    args = parser.parse_args()
    if not 0 < args.bytes <= PayloadPool.MAX_DOCUMENT:
        parser.error('bytes must be between 1 and 2000000000')
    print(json.dumps(measure(args.bytes, reserve_storage=args.reserve_storage), sort_keys=True))
