"""Isolated synthetic 20-minute experiment. No recording or network input.

    python3 -B tests/isolated-note/long_experiment.py --mock
    env -i LANG=C.UTF-8 UCX_VFS_ENABLE=n /pinned/python -I -B \
        tests/isolated-note/long_experiment.py --sealed /pinned/service

The second command is for the approved Linux supervisor after external verification
of interpreter, test sources, FFmpeg, service and runtime inventory. Requires a
local FFmpeg build with flite (or local macOS say for mock mode). No download.
The supervisor retains the result pipe across simulated client disconnects.
Killing the supervisor or restarting the host is outside this test.
"""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import resource
import select
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, process_time, sleep
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SECONDS = 1200
MANIFEST = '86c32b512b82c88a890e042d7a8ce167e8274762301154f98ced3a90b702497a'
ANCHORS = ('the silver lantern waits by the garden gate',
           'the bright yellow bicycle crosses the wooden bridge',
           'the golden apple marks the final line')


def require(condition, code):
    if not condition:
        raise ValueError(code)


def synthesize(ffmpeg):
    """Generate speech locally, then make one mono CBR Opus stream."""
    people = 'Alice Ben Clara David Emily Frank Grace Henry Julia Laura'.split()
    colors = 'red blue green brown orange purple white yellow'.split()
    things = 'backpack bicycle basket notebook sweater blanket umbrella suitcase'.split()
    places = 'market river station library museum harbor garden cafe'.split()
    lines = [ANCHORS[0]]
    for i in range(200):
        if i == 100:
            lines.append(ANCHORS[1])
        lines.append(f'{people[i%10]} took a {colors[i%8]} {things[i//8%8]} to the '
                     f'{places[i//5%8]} before meeting {people[(i+3)%10]} for lunch')
    lines.append(ANCHORS[2])
    reference = '. '.join(lines) + '.'
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'words').write_text(reference)
        options = [ffmpeg, '-nostdin', '-v', 'error']
        raw = ['-ar', '16000', '-ac', '1', '-f', 's16le', 'pipe:1']
        if sys.platform == 'darwin':
            subprocess.run(['/usr/bin/say', '-v', 'Samantha', '-r', '145', '-f', 'words',
                            '-o', 'voice.aiff'], cwd=tmp, check=True, timeout=120)
            source = ['-i', 'voice.aiff']
        else:
            source = ['-f', 'lavfi', '-i', 'flite=textfile=words:voice=slt']
        pcm = subprocess.check_output(options + source + raw, cwd=tmp, timeout=120)
        # Leave one second to accommodate atempo rounding. Reject excess trimming.
        speed = len(pcm) / (32000 * (SECONDS-1))
        require(0.5 <= speed <= 2, 'synthetic duration')
        adjusted = subprocess.check_output(options + ['-f','s16le','-ar','16000','-ac','1',
                                            '-i','pipe:0','-af',f'atempo={speed}'] + raw,
                                           input=pcm, timeout=60)
        require((SECONDS-4)*32000 <= len(adjusted) <= SECONDS*32000, 'anchor truncation')
        data = subprocess.check_output(options + ['-f','s16le','-ar','16000','-ac','1',
            '-i','pipe:0','-c:a','libopus','-b:a','24k','-vbr','off','-f','ogg','pipe:1'],
            input=adjusted.ljust(SECONDS*32000, b'\0'), timeout=60)
    return data, reference


def score(reference, text):
    ref, hyp = (re.findall('[a-z]+', line.lower()) for line in (reference, text))
    row = list(range(len(hyp)+1))
    for i, word in enumerate(ref, 1):
        current = [i]
        for j, candidate in enumerate(hyp, 1):
            current.append(min(current[-1]+1, row[j]+1, row[j-1]+(word != candidate)))
        row = current
    n = len(hyp)
    anchors = [a in ' '.join(section) for a, section in zip(
        ANCHORS, (hyp[:40], hyp[n*2//5:n*3//5], hyp[-40:]))]
    return dict(reference_words=len(ref), words=n, edits=row[-1], wer=row[-1]/len(ref),
                anchors=anchors)


@contextmanager
def job(operation, deadline, service=None):
    """One supervisor-owned process, independent of any short client poll."""
    read, write = os.pipe()
    owner = os.getpid()
    pid = os.fork()
    if not pid:
        try:
            if not service:
                os.setsid()
            os.close(read)
            if service:
                service.child(owner, {0:2, 1:2, 2:2, 3:write})
                write = 3
            result = operation()
            packet = json.dumps(result).encode()
            require(len(packet) <= 4096, 'summary size')
            os.write(write, packet)
            os._exit(0)
        except BaseException:
            os._exit(2)

    os.close(write)
    delivered = False

    def poll(seconds):
        nonlocal delivered
        left = deadline - monotonic()
        if left <= 0:
            raise TimeoutError
        ready, _, _ = select.select([read], [], [], min(left, seconds))
        if monotonic() >= deadline:
            raise TimeoutError
        if not ready:
            return None
        data = os.read(read, 4097)
        require(0 < len(data) <= 4096, 'worker failed or incomplete')
        result = json.loads(data)
        delivered = True
        return result

    try:
        yield pid, poll
    finally:
        os.close(read)
        # Allow a completed writer to exit. Kill the group on cancellation/stall.
        grace = min(deadline, monotonic()+0.25)
        while monotonic() < grace:
            finished, status = os.waitpid(pid, os.WNOHANG)
            if finished:
                if delivered:
                    require(os.waitstatus_to_exitcode(status) == 0, 'worker exit')
                break
            sleep(0.005)
        else:
            try:
                os.killpg(pid, signal.SIGKILL)
            except ProcessLookupError:
                os.kill(pid, signal.SIGKILL)
            os.waitpid(pid, 0)
            require(not delivered, 'worker failed to close')


def regressions():
    require(score('red blue green', 'red black green')['edits'] == 1, 'word score')
    with job(lambda: (sleep(0.12), dict(pid=os.getpid()))[1], monotonic()+3) as (pid, poll):
        require(poll(0.01) is None, 'premature result')
        require(poll(2) == dict(pid=pid), 'reconnect')
    try:
        with job(lambda: sleep(30), monotonic()+0.1) as (pid, poll):
            poll(1)
    except TimeoutError:
        try:
            os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            return
    raise AssertionError('timed out worker not reaped')


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--mock', action='store_true')
    mode.add_argument('--sealed', type=Path)
    args = parser.parse_args()
    service = None
    if args.sealed:
        require(sys.platform == 'linux' and sys.flags.isolated and sys.flags.dont_write_bytecode
                and os.environ.get('UCX_VFS_ENABLE') == 'n' and args.sealed.is_absolute(), 'isolation')
        sys.path[:0] = [str(args.sealed), str(HERE)]
        import dot_voice_service as service
        service.seal()
        config = service.check_bundle(MANIFEST)
    else:
        root = HERE.parents[1]
        sys.path[:0] = [str(HERE), str(root/'clients'), str(root/'whatsapp_mcp')]
        config = dict(model_dir=None, model=None, ffmpeg=dict(path=shutil.which('ffmpeg')))
    regressions()
    ffmpeg = config['ffmpeg']['path']
    before = monotonic()
    data, reference = synthesize(ffmpeg)
    digest = sha256(data).hexdigest()
    start = monotonic()
    deadline = start + 285

    def run():
        sys.path.insert(0, str(HERE))
        import dot_voice_whole as whole
        require(Path(whole.__file__).resolve() == HERE/'dot_voice_whole.py', 'adapter')
        metrics = {}
        cpu = process_time()
        # These isolated test-only limits never reach the installed adapter.
        with patch.object(whole, 'MAX_SECONDS', SECONDS), patch.object(whole, 'MAX_BYTES', 4 << 20):
            with patch.object(whole.worker, '_recognize', wraps=whole.worker._recognize) as infer:
                if args.mock:
                    infer.return_value = 'simulated'
                result = whole.recognize(data, digest=digest, duration_ms=SECONDS*1000,
                    model_dir=config['model_dir'], model_hashes=config['model'], ffmpeg=ffmpeg,
                    deadline=deadline, timings=metrics, warmed=object() if args.mock else None)
                require(infer.call_count == 1 and result.samples == 16000*SECONDS, 'job shape')
        metrics.update(cpu_s=round(process_time()-cpu, 3),
                       maxrss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss *
                       (1 if sys.platform == 'darwin' else 1024))
        if not args.mock:
            metrics.update(score(reference, result.text))
        return metrics

    with job(run, deadline, service) as (_, poll):
        require(poll(0) is None, 'early reply')
        # Drop the client observer. A fresh observer queries the same handle.
        result = poll(285)
    require(result is not None, 'missing result')
    print(json.dumps(dict(mock=args.mock, seconds=SECONDS, bytes=len(data), sha256=digest,
                          preparation_s=round(start-before, 3), job_s=round(monotonic()-start, 3),
                          **result)))
    if not args.mock:
        require(all(result['anchors']), 'anchor failure')


if __name__ == '__main__':
    main()
