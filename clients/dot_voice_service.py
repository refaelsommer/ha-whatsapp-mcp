"""One attested offline Dot invocation. Linux only, run with env -i and -I -B.

Caller must pin this file, interpreter and private host before launch. The
manifest digest is authenticated by the caller, never derived from a request.
Only the outer Node process touches the raw terminal after readiness. Neither
the optional relay nor the inner fixed controller receives MCP credentials.
"""
import ctypes
import errno
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import re
import resource
import select
import signal
import socket
import stat
import subprocess
import sys
import termios
from time import monotonic, sleep, time
import tty


ROOT = Path(__file__).resolve().parent
FILES = {'dot_voice_service.py', 'dot_voice_node.mjs', 'dot_voice_host.mjs',
         'dot_voice_public.mjs', 'dot_voice_parallel.py', 'dot_voice_bridge.py',
         'dot_voice_worker.py', 'voice_pipeline.py', 'dot_voice_authority.mjs',
         'dot_voice_courier.mjs', 'dot_voice_relay.mjs'}
RELAY_FILES = {'dot_voice_authority.mjs', 'dot_voice_courier.mjs', 'dot_voice_relay.mjs'}
RESERVE = 15
MAX_START = 30
REAP = 5
WATCH = .05
SHUTDOWN = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)
PR_SET_CHILD_SUBREAPER = 36
PR_SET_NO_NEW_PRIVS = 38
PR_SET_PDEATHSIG = 1


def require(ok):
    if not ok:
        raise ValueError('unavailable')


def prctl(option, value):
    require(ctypes.CDLL(None).prctl(option, value, 0, 0, 0) == 0)


def seal():
    """Deny network creation and transmission before loading third-party code."""
    prctl(PR_SET_NO_NEW_PRIVS, 1)
    prctl(PR_SET_CHILD_SUBREAPER, 1)
    lib = ctypes.CDLL('libseccomp.so.2')
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    lib.seccomp_load.argtypes = lib.seccomp_release.argtypes = [ctypes.c_void_p]
    lib.seccomp_release.restype = None
    ctx = lib.seccomp_init(0x7fff0000)  # SCMP_ACT_ALLOW
    require(ctx)
    try:
        for name in (b'socket', b'socketpair', b'connect', b'sendmsg', b'sendto',
                     b'sendmmsg', b'io_uring_setup'):
            number = lib.seccomp_syscall_resolve_name(name)
            require(number >= 0)
            require(lib.seccomp_rule_add(ctx, 0x00050000 | errno.EPERM, number, 0) == 0)
        require(lib.seccomp_load(ctx) == 0)
    finally:
        lib.seccomp_release(ctx)
    for create in (socket.socket, socket.socketpair):
        try:
            create()
        except OSError as exc:
            require(exc.errno == errno.EPERM)
        else:
            raise ValueError('seal')


def safe(path, *, directory=False):
    mode = path.lstat().st_mode
    require(path.is_absolute() and path.resolve() == path and not mode & 0o022)
    require(stat.S_ISDIR(mode) if directory else stat.S_ISREG(mode))
    return path


def verify(path, digest):
    with safe(path).open('rb') as src:
        require(hashlib.file_digest(src, 'sha256').hexdigest() == digest)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def check_bundle(pin):
    safe(ROOT, directory=True)
    manifest = safe(ROOT / 'manifest.json')
    require(manifest.stat().st_size <= 16384)
    data = manifest.read_bytes()
    require(hashlib.sha256(data).hexdigest() == pin)
    m = json.loads(data, object_pairs_hook=unique)
    require(set(m) == {'version','python','node','ffmpeg','files','model','model_dir'}
            and type(m['version']) is int and m['version'] == 1 and set(m['files']) == FILES)
    model = safe(Path(m['model_dir']), directory=True)
    require(all(p.name in FILES or p == manifest or p == model for p in ROOT.iterdir()))
    for name in FILES:
        verify(ROOT / name, m['files'][name])
    for name in ('python', 'node', 'ffmpeg'):
        keys = {'path','sha256'} if name == 'ffmpeg' else {'path','sha256','version'}
        require(set(m[name]) == keys)
        path = Path(m[name]['path'])
        require(path.is_absolute() and os.access(path, os.X_OK))
        verify(path.resolve() if name == 'python' else path, m[name]['sha256'])
    require(sys.executable == m['python']['path'] and sys.version_info >= (3,11)
            and platform.python_version() == m['python']['version'])
    node = m['node']
    output = subprocess.run([node['path'], '--version'], stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, timeout=5, check=True)
    require(output.stdout == (node['version']+'\n').encode()
            and re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', node['version'])
            and tuple(map(int,node['version'][1:].split('.'))) >= (22,13,0))
    ffmpeg = Path(m['ffmpeg']['path'])
    require(ffmpeg.name == 'ffmpeg')
    os.environ['PATH'] = str(ffmpeg.parent)
    require(version('faster-whisper') == '1.2.1')
    sys.path.insert(0, str(ROOT))
    import dot_voice_worker as worker
    require(set(m['model']) == {p.name for p in model.iterdir()} == worker.MODEL_FILES
            and m['model']['model.bin'] == worker.WEIGHTS)
    for name in worker.MODEL_FILES:
        verify(model / name, m['model'][name])
    return m


def announce(**fields):
    line = json.dumps(fields, separators=(',', ':')).encode('ascii') + b'\n'
    require(os.write(1, line) == len(line))


def child(parent, mapping):
    # Duplicates at high fd numbers prevent clobbering an opposite pipe end.
    import fcntl
    for sig in SHUTDOWN:
        signal.signal(sig, signal.SIG_DFL)
    os.setsid()
    prctl(PR_SET_PDEATHSIG, signal.SIGKILL)
    require(os.getppid() == parent)
    copies = {fd: fcntl.fcntl(src, fcntl.F_DUPFD_CLOEXEC, 10) for fd, src in mapping.items()}
    for fd, src in copies.items():
        os.dup2(src, fd)
    os.closerange(max(mapping)+1, os.sysconf('SC_OPEN_MAX'))


def worker_job(m, language, width):
    from dot_voice_bridge import run
    from dot_voice_parallel import ParallelSession
    with ParallelSession(m['model_dir'], m['model'], None if language=='auto' else language,
                         width=width) as session:
        os.write(5, b'W')
        os.close(5)
        return 0 if run(session, 3, 4) else 2


def node_job(m, width, lease, mode, deadline=None):
    node = m['node']['path']
    args = [node, '--permission', '--disallow-code-generation-from-strings']
    if mode == 'relay-v1':
        entry = 'dot_voice_relay.mjs'
        allowed = RELAY_FILES | {'dot_voice_host.mjs'}
        option = str(deadline)
    else:
        entry = 'dot_voice_node.mjs'
        allowed = {entry, 'dot_voice_host.mjs', 'dot_voice_public.mjs'}
        option = mode
    args.extend('--allow-fs-read='+str(ROOT / filename) for filename in sorted(allowed))
    args += [str(ROOT / entry), str(width), str(lease), option]
    os.execve(node, args, dict(LANG='C.UTF-8', UCX_VFS_ENABLE='n', DOT_VOICE_READY='1'))


def reap(children, end):
    exits = {}
    while True:
        try:
            pid, status = os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            return exits
        if pid:
            exits[pid] = os.waitstatus_to_exitcode(status)
            # The relay can still be returning a bounded, multi-frame result
            # after closing its private controller. Its outer stop or a failed
            # controller starts the short deadline for any remaining children.
            if (children.get('peer', children.get('node')) == pid or
                    (children.get('node') == pid and exits[pid] != 0)):
                end = min(end, monotonic()+REAP)
        else:
            require(monotonic() < end)
            sleep(WATCH)


def interrupt(signum, frame):
    raise InterruptedError()


def supervise(m, ready, mode, end):
    node_in, worker_out = os.pipe()
    worker_in, node_out = os.pipe()
    os.set_blocking(node_in, False)
    os.set_blocking(node_out, False)
    notice, notify = os.pipe()
    relay = mode == 'relay-v1'
    width, lease = ready['width'], ready['lease_expires']
    fds = [node_in, worker_out, worker_in, node_out, notify]
    jobs = [('worker', (m,ready['language'],width), {0:2,1:2,2:2,3:worker_in,4:worker_out,5:notify})]
    stdin, stdout = 0, 1
    if relay:
        # Keep each side's request and reply descriptors private. Only the
        # relay owns the outer terminal. Neither Node process can spawn.
        stdin, peer_out = os.pipe()
        peer_in, stdout = os.pipe()
        fds.extend((stdin,peer_out,peer_in,stdout))
        jobs.append(('peer', (m,width,lease,mode,ready['deadline']),
                     {0:0,1:1,2:2,3:peer_in,4:peer_out,5:notify}))
    jobs.append(('node', (m,width,lease,'fixed-v1' if relay else mode),
                 {0:stdin,1:stdout,2:2,3:node_in,4:node_out,5:notify}))
    parent = os.getpid()
    children = {}
    try:
        for name, args, mapping in jobs:
            pid = os.fork()
            if pid == 0:
                try:
                    child(parent, mapping)
                    os._exit((worker_job if name == 'worker' else node_job)(*args))
                except BaseException:
                    os._exit(1)
            children[name] = pid
        for fd in fds:
            os.close(fd)
        for sig in SHUTDOWN:
            signal.signal(sig, interrupt)
        startup = min(end, monotonic()+MAX_START, monotonic()+ready['lease_expires']-time()-RESERVE)
        expected = b'ARW' if relay else b'RW'
        flags = b''
        while len(flags) < len(expected):
            require(select.select([notice], [], [], max(0, startup-monotonic()))[0])
            chunk = os.read(notice, len(expected))
            require(chunk)
            flags += chunk
        os.close(notice)
        require(bytes(sorted(flags)) == expected and monotonic() < startup)
        require(os.waitid(os.P_ALL, 0, os.WNOHANG | os.WEXITED | os.WNOWAIT) is None)
        announce(state='ready', **ready)
        exits = reap(children, end)
        status = {name: exits[children[name]] for name in ('node', 'worker')}
        if relay:
            status['peer'] = exits[children['peer']]
        children.clear()
        require(status['node'] == 0 and status['worker'] in (0,2))
        require(not relay or status['peer'] == 0)
        announce(state='closed', nonce=ready['nonce'], **status)
    finally:
        if children:
            for sig in SHUTDOWN:
                signal.signal(sig, signal.SIG_IGN)
            for pid in children.values():
                try:
                    os.killpg(pid, signal.SIGKILL)
                except ProcessLookupError:
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
            reap(children, monotonic()+REAP)


def main(argv):
    require(sys.platform=='linux' and sys.flags.isolated and sys.flags.dont_write_bytecode)
    require(set(os.environ) <= {'LANG','LC_CTYPE','UCX_VFS_ENABLE'}
            and os.getenv('UCX_VFS_ENABLE')=='n' and os.getenv('LANG')=='C.UTF-8')
    require(len(argv) in (6,7))
    pin, language, width, lease, deadline, nonce = argv[:6]
    mode = argv[6] if len(argv)==7 else 'fixed-v1'
    require(len(argv)==6 or mode=='relay-v1' or (mode=='public-v1' and language=='en'))
    require(re.fullmatch('[a-f0-9]{64}',pin) and re.fullmatch('[a-f0-9]{32}',nonce)
            and language in ('en','he','auto') and re.fullmatch('[2-8]',width)
            and all(re.fullmatch('[0-9]{1,12}', n) for n in (lease,deadline)))
    lease, deadline = int(lease), int(deadline)
    now = time()
    require(now+RESERVE < lease <= now+301 and lease <= deadline <= now+3600)
    end = monotonic()+deadline-now-RESERVE
    require(os.isatty(0) and os.isatty(1) and os.ttyname(0)==os.ttyname(1))
    tty.setraw(0, termios.TCSAFLUSH)
    resource.setrlimit(resource.RLIMIT_CORE, (0,0))
    os.closerange(3, os.sysconf('SC_OPEN_MAX'))
    seal()
    m = check_bundle(pin)
    ready = dict(nonce=nonce,manifest=pin,language=language,width=int(width),
                 lease_expires=lease,deadline=deadline)
    if mode!='fixed-v1':
        ready['mode'] = mode
    supervise(m, ready, mode, end)


if __name__ == '__main__':
    try:
        fd = os.open(os.devnull, os.O_RDWR)
        os.dup2(fd, 2)
        os.close(fd)
        main(sys.argv[1:])
    except BaseException:
        sys.exit(1)
