"""Offline Linux trial on the approved Dot host, with two pinned synthetic inputs.

Run a trusted copy with env -i LANG=C.UTF-8 UCX_VFS_ENABLE=n PYTHON -I -B
rehearse.py BUNDLE MANIFEST_SHA CALLER_DIR CALLER_PINS_SHA PUBLIC_OGG SHORT_OGG.
Never grant the caller permission to spawn or select a program. Only this parent
can launch the two services. Their PTY contents never reach diagnostic output.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import resource
import runpy
import signal
import subprocess
import sys
import termios
from time import monotonic, time

PUBLIC = (213220, '2d6c573f05c293861d0af18856308c7fea3b775bcc79193fb2387128230bd2e5')
SHORT = (13978, 'fe57e0769e23973da131180fdd4d633168d187eb80b441d96d701af4d479f987')
ENV = {'LANG': 'C.UTF-8', 'UCX_VFS_ENABLE': 'n'}
FRAME = 32768
TRIAL = 300
CLEANUP = 30
METRICS = {'public_ms', 'short_ms', 'total_ms', 'public_frames', 'short_frames',
           'reads', 'checks', 'reports'}
FLAGS = {'public_ok', 'short_ok', 'closed', 'revoked_ok'}
stage = 'attestation'


def require(ok):
    if not ok:
        raise ValueError('refused')


def unique(items):
    data = dict(items)
    require(len(data) == len(items))
    return data


def pinned(path, expected, size=None):
    require(path.is_absolute() and path.resolve() == path and path.is_file()
            and not path.stat().st_mode & 0o022)
    if size is not None:
        require(path.stat().st_size == size)
    with path.open('rb') as stream:
        require(hashlib.file_digest(stream, 'sha256').hexdigest() == expected)
    return path


def index(path, expected):
    require(path.stat().st_size <= 16384)
    data = json.loads(pinned(path, expected).read_bytes(), object_pairs_hook=unique)
    require(isinstance(data, dict))
    return data


def interrupt(*_):
    raise InterruptedError()


def shutdown(proc):
    # Let the service supervisor close and reap its own worker process groups.
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def receive(fd, limit):
    data = bytearray()
    while b'\n' not in data:
        piece = os.read(fd, limit)
        require(piece and len(data) + len(piece) <= limit)
        data.extend(piece)
    require(re.fullmatch(rb'[ -~]+\n', data))
    return data.decode('ascii')


def send(fd, data):
    pending = memoryview(data.encode('ascii'))
    while pending:
        count = os.write(fd, pending)
        require(count > 0)
        pending = pending[count:]


def request(caller):
    data = json.loads(receive(caller.stdout.fileno(), 2 * FRAME + 256), object_pairs_hook=unique)
    require(isinstance(data, dict))
    return data


def respond(caller, **reply):
    send(caller.stdin.fileno(), json.dumps(reply, separators=(',', ':')) + '\n')


def session(caller, script, pin, mode, number, nonces, *, language='en', callback=None, expiry=None, observe=None):
    global stage
    require(language in ('en', 'he', 'auto'))

    def next_request():
        while True:
            args = request(caller)
            if callback is None or args.get('op') in ('launch', 'exchange'):
                return args
            # Only the trusted embedding may handle non-terminal operations.
            # It owns validation of their schema and authorization.
            respond(caller, **callback(args))

    stage = mode + '_launch'
    args = next_request()
    require(set(args) == {'op', 'mode', 'nonce', 'language', 'width', 'lease_expires', 'deadline'}
            and args['op'] == 'launch' and args['mode'] == mode and args['language'] == language
            and type(args['width']) is int and args['width'] == 8)
    nonce, lease, deadline = args['nonce'], args['lease_expires'], args['deadline']
    require(re.fullmatch('[a-f0-9]{32}', nonce) and nonce not in nonces)
    nonces.add(nonce)
    require(type(lease) is int and type(deadline) is int
            and time() + 15 < lease <= time() + 301 and lease <= deadline <= time() + 3600)
    if expiry is not None:
        require(type(expiry) is int and lease == deadline == expiry)
    command = [sys.executable, '-I', '-B', script, pin, language, '8', str(lease),
               str(deadline), nonce, mode]
    master, slave = os.openpty()
    try:
        service = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=subprocess.DEVNULL,
                                   env=ENV, start_new_session=True)
    except BaseException:
        os.close(master)
        raise
    finally:
        os.close(slave)
    try:
        line = receive(master, FRAME)
        require(json.loads(line, object_pairs_hook=unique) ==
                dict(state='ready', nonce=nonce, manifest=pin, language=language, width=8,
                     lease_expires=lease, deadline=deadline, mode=mode))
        require(not termios.tcgetattr(master)[3] & (termios.ECHO | termios.ICANON))
        respond(caller, session_id=number, output=line)
        stage = mode + '_exchange'
        while True:
            data = next_request()
            require(set(data) == {'op','session_id','chars'} and data['op'] == 'exchange'
                    and type(data['session_id']) is int and data['session_id'] == number)
            chars = data['chars']
            require(len(chars) <= FRAME and re.fullmatch(r'[ -~]+\n', chars) and chars != '?\n')
            if chars == '!\n':
                stage = mode + '_exit'
            send(master, chars)
            line = receive(master, FRAME)
            if chars == '!\n':
                expected = dict(state='closed', nonce=nonce, node=0, worker=0)
                if mode == 'relay-v1':
                    expected['peer'] = 0
                require(json.loads(line, object_pairs_hook=unique) == expected)
                require(service.wait(timeout=10) == 0)
                respond(caller, exit_code=0, output=line)
                return
            if observe is not None:
                observe(chars, line)
            respond(caller, session_id=number, output=line)
    finally:
        os.close(master)
        shutdown(service)


def metrics(caller):
    data = request(caller)
    require(set(data) == METRICS | FLAGS | {'op'} and data.pop('op') == 'metrics')
    require(all(data[k] is True for k in FLAGS))
    require((data['reads'],data['checks'],data['reports'])==(1,2,1))
    for key in METRICS:
        value = data[key]
        require(type(value) in (int, float) and math.isfinite(value) and 0 <= value <= TRIAL * 1000)
        if not key.endswith('_ms'):
            require(type(value) is int)
    require(caller.wait(timeout=10) == 0 and not caller.stdout.read(1))
    return data


def prepare(root, pin, directory, source_pin, entry, pinfile='service-caller-pins.json'):
    """Seal the process, verify the service and return pinned caller paths."""
    require(sys.platform == 'linux' and sys.flags.isolated and sys.flags.dont_write_bytecode)
    require(set(os.environ) <= set(ENV) | {'LC_CTYPE'} and all(os.getenv(k) == v for k,v in ENV.items()))
    resource.setrlimit(resource.RLIMIT_CORE, (0,0))
    os.closerange(3, os.sysconf('SC_OPEN_MAX'))
    manifest = index(root / 'manifest.json', pin)
    name = 'dot_voice_service.py'
    script = pinned(root / name, manifest['files'][name])
    require(sys.executable == manifest['python']['path'])
    pinned(Path(sys.executable).resolve(), manifest['python']['sha256'])
    node = pinned(Path(manifest['node']['path']), manifest['node']['sha256'])
    service = runpy.run_path(str(script))
    service['seal']()
    require(service['check_bundle'](pin) == manifest)
    require(re.fullmatch('[a-z_0-9-]+[.]json', pinfile))
    files = index(directory / pinfile, source_pin)
    require(entry in files and len(files) <= 32)
    allowed = []
    for filename, digest in files.items():
        require(re.fullmatch('dot_voice_[a-z_0-9]+[.]mjs', filename))
        allowed.append(pinned(directory / filename, digest))
    require(all(not set('*?,[]') & set(str(p)) for p in allowed))
    return service, script, node, allowed


def rehearse(argv):
    global stage
    folder, pin, source, source_pin, wide, short = argv
    root, directory = Path(folder), Path(source)
    entry = 'dot_voice_rehearse.mjs'
    service, script, node, allowed = prepare(root, pin, directory, source_pin, entry)
    for path, (length, digest) in ((wide, PUBLIC), (short, SHORT)):
        allowed.append(pinned(Path(path), digest, length))
    require(all(not set('*?,[]') & set(str(p)) for p in allowed))
    command = [node, '--permission', '--disallow-code-generation-from-strings',
               *('--allow-fs-read=' + str(path) for path in allowed),
               directory / entry, wide, short, pin]
    stage = 'caller'
    caller = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, env=ENV, cwd=directory, start_new_session=True)
    try:
        nonces = set()
        for number, mode in enumerate(('public-v1','relay-v1'), 1):
            session(caller, script, pin, mode, number, nonces)
        stage = 'metrics'
        result = metrics(caller)
    finally:
        # seal() makes this process a subreaper too. Account for any orphans
        # even when an exchange failed or the service had to be terminated.
        signal.alarm(0)
        shutdown(caller)
        caller.stdin.close()
        caller.stdout.close()
        require(not service['reap']({}, monotonic() + CLEANUP))
    return result


if __name__ == '__main__':
    try:
        for sig in (signal.SIGALRM, signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, interrupt)
        signal.alarm(TRIAL)
        output = rehearse(sys.argv[1:])
        signal.alarm(0)
        print(json.dumps(output, sort_keys=True))
    except BaseException:
        sys.exit('rehearsal stopped: ' + stage)
