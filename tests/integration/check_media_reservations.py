"""Run ONLY on a dedicated 12 MiB tmpfs, e.g. the CI container mount.

Two separate processes simultaneously request 8 MiB. At most one may succeed;
both may lose a non-transactional filesystem allocation race. An uncontended
retry must succeed, and closing descriptors must restore the mount's space.
No network, WhatsApp, shared account metadata or persistent payload files.
"""
import hashlib
import multiprocessing
import os
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'candidates'))
from media_payload import PayloadPool, PayloadError


def attempt(directory, account, barrier, release, output):
    pool = PayloadPool(directory, 8*1024*1024, reserve=0, reserve_storage=True)
    try:
        barrier.wait(timeout=5)
        try:
            pool.begin(account, 'job', 8*1024*1024, 'a'*64, 300)
            stream = pool.jobs[(account,'job')]['file']
            # Verify writes within the reserved extent and independent hashing.
            data = b'x'*262144
            pool.upload(account,'job',0,data,hashlib.sha256(data).hexdigest())
            output.put(('admitted', os.fstat(stream.fileno()).st_blocks*512))
        except PayloadError:
            output.put(('denied',0))
        if not release.wait(10): raise RuntimeError('fixture release timeout')
    finally:
        pool.close()


def crash_probe(root, ctx):
    # Retain synchronization objects until the child exits. Passing temporary
    # Event/Barrier objects can unlink their semaphores before spawn unpickles.
    output = ctx.Queue()
    barrier, release = ctx.Barrier(1), ctx.Event()
    worker = ctx.Process(target=attempt, args=(root,'person-a',barrier,release,output))
    worker.start()
    try:
        result = output.get(timeout=10)
        assert result[0] == 'admitted', result
        assert result[1] >= 8*1024*1024
        assert not list(Path(root).iterdir())
    finally:
        if worker.is_alive(): worker.kill()
        worker.join(10)
        output.close()
    assert worker.exitcode is not None and worker.exitcode != 0
    return result[1]


def main():
    root = Path(sys.argv[1])
    before = shutil.disk_usage(root)
    # Refuse to simulate pressure on an arbitrary host disk.
    if sys.platform != 'linux' or before.total != 12*1024*1024 or list(root.iterdir()):
        raise RuntimeError('Dedicated empty 12 MiB Linux tmpfs required')
    ctx = multiprocessing.get_context('spawn')
    barrier, release, output = ctx.Barrier(2), ctx.Event(), ctx.Queue()
    workers = [ctx.Process(target=attempt,args=(root,account,barrier,release,output))
               for account in ('person-a','person-b')]
    try:
        for worker in workers: worker.start()
        results = [output.get(timeout=10) for _ in workers]
        assert sum(value[0] == 'admitted' for value in results) <= 1, results
        assert all(value[0] in ('admitted','denied') for value in results), results
        if any(value[0] == 'admitted' for value in results):
            assert max(value[1] for value in results) >= 8*1024*1024
        assert not list(root.iterdir())
    finally:
        release.set()
        for worker in workers:
            worker.join(10)
            if worker.is_alive(): worker.kill(); worker.join()
    assert all(worker.exitcode == 0 for worker in workers)
    assert shutil.disk_usage(root).free == before.free
    assert not list(root.iterdir())
    # An uncontended retry must admit; OS cleanup must also work when no Python
    # finally block can execute. This prevents an always-deny implementation
    # from passing the concurrent overcommit test above.
    crash_probe(root, ctx)
    assert shutil.disk_usage(root).free == before.free
    assert not list(root.iterdir())
    print('PASS: two-process reservation, bounded upload, graceful/crash release, free-space restoration')


if __name__ == '__main__': main()
