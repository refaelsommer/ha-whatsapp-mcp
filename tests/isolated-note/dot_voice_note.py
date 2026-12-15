"""One installed private voice-note operation. No account, network or storage API.

The retained host owns start, fresh public checks, scope and all RPCs. This
supervisor checks the projected wire data independently before recognition.
Each disposable recognizer uses two directed anonymous pipes. The private
child starts with no recording and receives one frame after authorization.
"""
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import resource
import select
import signal
from struct import Struct
import sys
import termios
from time import monotonic, time
import tty

PUBLIC_SHA = '2d6c573f05c293861d0af18856308c7fea3b775bcc79193fb2387128230bd2e5'
ANCHOR = 'fe5e6363a56ebef074bdf3c2250f94e3add4c296320b210ea4985c4854461c4f'
PAGE = 196608
MAX_BYTES = 1280 * 1024
HEADER = Struct('!I32s')  # Duration (ms), raw SHA-256. EOF bounds the media.
FRAME = 32000
MAX_REPLY = 15000
MAX_CHILD_REPLY = 100 * 1024  # Escaped JSON, 8190 astral code points plus timings.
MAX_TRANSCRIPT = 8190  # Includes room for the server-added robot and space.
TEXT_BLOCK = 9600  # 12800 ASCII characters before frame metadata.
RESERVE = 15
MIN_START = 75
CHILD_TIMINGS = {'warm_start_ms', 'model_ready_ms', 'model_ms', 'decode_ms', 'recognition_ms'}
PAGE_FIELDS = frozenset('part parts part_start_ms part_end_ms mime_type byte_offset byte_count '
                        'part_bytes part_complete part_sha256 chunk_sha256 audio_base64 '
                        'lease_expires gaps'.split())


class Refused(Exception):
    """Only fixed local labels may reach the host."""


def check(ok, code):
    if not ok:
        raise Refused(code)


def same(data, **fields):
    for key, value in fields.items():
        check(type(data.get(key)) is type(value) and data[key] == value, key)


def fresh(data):
    expiry = data.get('lease_expires')
    check(type(expiry) is int and time() + RESERVE < expiry <= time() + 305, 'lease_expires')


class Note:
    """Transfer pages are fragments of exactly one authenticated recording."""
    def __init__(self):
        self.data = bytearray()
        self.digest = self.size = self.duration = None

    def add(self, page):
        offset = len(self.data)
        same(page, part=0, parts=1, part_start_ms=0, byte_offset=offset, gaps=0,
             mime_type='audio/ogg')
        fresh(page)  # A new server expiry never changes the process deadline.
        for key, maximum in [('part_bytes', MAX_BYTES), ('part_end_ms', 420000)]:
            check(type(page.get(key)) is int and 0 < page[key] <= maximum, key)
        if page['part_end_ms'] <= 300000:
            check(page['part_bytes'] <= 1024 * 1024, 'part_bytes')
        digest = page.get('part_sha256')
        check(type(digest) is str and re.fullmatch('[a-f0-9]{64}', digest), 'part_sha256')
        if not offset:
            self.size, self.duration, self.digest = page['part_bytes'], page['part_end_ms'], digest
        same(page, part_bytes=self.size, part_end_ms=self.duration, part_sha256=self.digest)
        count = min(PAGE, self.size - offset)
        check(count > 0, 'extra_page')
        complete = offset + count == self.size
        same(page, byte_count=count, part_complete=complete)
        if not complete:
            same(page, next_byte_offset=offset+count)
        check(set(page) == (PAGE_FIELDS if complete else PAGE_FIELDS | {'next_byte_offset'}),
              'page_shape')
        encoded = page['audio_base64']
        try:
            block = base64.b64decode(encoded, validate=True)
        except (TypeError, ValueError):
            raise Refused('encoding') from None
        check(len(block) == count and base64.b64encode(block).decode() == encoded, 'byte_count')
        same(page, chunk_sha256=sha256(block).hexdigest())
        self.data.extend(block)
        if complete:
            check(sha256(self.data).hexdigest() == self.digest, 'whole_digest')
        return complete


def receipt(data, digest):
    check(set(data) == {'state','stage','part','part_sha256','completed','gaps',
                        'progress_percent','lease_expires'}, 'report_shape')
    same(data, state='reported', stage='recognition', part=0, part_sha256=digest,
         completed=1, gaps=0, progress_percent=100)
    fresh(data)


def authorization(data, digest):
    check(type(data) is dict and set(data) == {'state','part','part_sha256'}, 'verify_shape')
    same(data, state='authorized', part=0, part_sha256=digest)


def canonical(text):
    words = re.sub('[^a-z0-9]+', ' ', text.lower().replace('’','').replace("'",'')).strip()
    return sha256(re.sub(r'\b7\b', 'seven', words).encode()).hexdigest()


def wire(message):
    return json.dumps(message, ensure_ascii=True, separators=(',', ':'), allow_nan=False).encode()+b'\n'


def write(fd, data):
    while data:
        sent = os.write(fd, data)
        check(sent > 0, 'write')
        data = data[sent:]


def elapsed(start):
    return int((monotonic() - start) * 1000)


def send_note(fd, response, data, end):
    """Bound the handoff even when the child is busy or blocked in model load."""
    os.set_blocking(fd, False)
    pending = memoryview(data)
    while pending:
        ready, writable, _ = select.select([0, response], [fd], [], max(0, end-monotonic()))
        check(0 not in ready, 'cancelled')
        check(monotonic() < end, 'deadline')
        if response in ready:
            break  # Early worker failure. Collect its category and exit status.
        check(fd in writable, 'deadline')
        try:
            count = os.write(fd, pending)
        except BrokenPipeError:
            break
        check(count > 0, 'write')
        pending = pending[count:]
    return not pending


def run_child(service, config, language, end, acquire, *, warm=False):
    """Fork before media acquisition and library import. Reap before release."""
    check(monotonic() < end, 'deadline')
    parent = os.getpid()
    read_fd, send_fd = os.pipe()
    input_fd, output_fd = os.pipe()
    start = monotonic()
    pid = os.fork()
    if pid == 0:
        try:
            service.child(parent, {0:2, 1:2, 2:2, 3:send_fd, 4:input_fd})
            from dot_voice_whole import recognize, warm_model
            from voice_pipeline import Failure
            metrics = {}
            try:
                model = None
                if warm:
                    metrics['warm_start_ms'] = elapsed(start)
                    model = warm_model(config['model_dir'], config['model'], end, metrics)
                    metrics['model_ready_ms'] = elapsed(start)
                with os.fdopen(4, 'rb') as source:
                    duration, digest = HEADER.unpack(source.read(HEADER.size))
                    data = source.read(MAX_BYTES + 1)
                result = recognize(data, duration_ms=duration, digest=digest.hex(), deadline=end,
                                   model_dir=config['model_dir'], model_hashes=config['model'],
                                   ffmpeg=config['ffmpeg']['path'], language=language, timings=metrics,
                                   warmed=model)
                write(3, wire(dict(text=result.text, metrics=metrics)))
            except Failure as exc:
                code = str(exc)
                if code in {'format','duration','recognition','recognition_resource','model','decode','decode_timeout',
                            'integrity','no_speech','lease_deadline','result_size'}:
                    write(3, wire(dict(error=code)))
                os._exit(2)
            os._exit(0)
        except BaseException:
            os._exit(3)
    os.close(send_fd)
    os.close(input_fd)
    try:
        with os.fdopen(output_fd, 'wb', buffering=0) as target:
            data, duration, digest = acquire()
            submitted = elapsed(start)
            payload = HEADER.pack(duration, bytes.fromhex(digest)) + data
            sent = send_note(target.fileno(), read_fd, payload, end)
            del payload, data
        buf = bytearray()
        while True:
            ready, _, _ = select.select([read_fd, 0], [], [], max(0, end-monotonic()))
            check(0 not in ready, 'cancelled')  # no legal input during inference
            check(read_fd in ready, 'deadline')
            chunk = os.read(read_fd, MAX_CHILD_REPLY)
            if not chunk:
                break
            buf.extend(chunk)
            check(len(buf) <= MAX_CHILD_REPLY, 'result_size')
        exits = service.reap({'worker':pid}, end)
        status = exits.get(pid)
        pid = None
        check(len(exits) == 1 and status in (0, 2) and buf, 'child_exit')
        result = json.loads(buf)
        if status == 2:
            raise Refused(result['error'])
        check(sent, 'handoff')
        check(monotonic() < end, 'deadline')
        if warm:
            metrics = result['metrics']
            check(type(metrics) is dict and set(metrics) == CHILD_TIMINGS and
                  all(type(v) is int and 0 <= v <= 301000 for v in metrics.values()), 'timing')
            ready = metrics['model_ready_ms']
            check(metrics['warm_start_ms'] <= ready, 'timing')
            # These are offsets from one fork. Neither wait is added to model_ms.
            metrics.update(authorized_ms=submitted, wait_ms=max(0, submitted-ready),
                           model_wait_ms=max(0, ready-submitted))
        return result
    finally:
        os.close(read_fd)
        if pid:
            try:
                os.killpg(pid, signal.SIGKILL)
            except ProcessLookupError:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            service.reap({'worker':pid}, monotonic()+service.REAP)


class Port:
    def __init__(self, nonce, expiry):
        self.nonce = nonce
        self.expiry = expiry
        self.end = monotonic()+expiry-time()-RESERVE
        self.seq = 0

    def guard(self):
        check(monotonic() < self.end and time()+RESERVE < self.expiry, 'deadline')

    def emit(self, state, **fields):
        self.guard()
        packet = wire(dict(state=state, seq=self.seq, nonce=self.nonce, **fields))
        check(len(packet) <= MAX_REPLY, 'result_size')
        write(1, packet)

    def receive(self, unique):
        payload = bytearray()
        while True:
            line = bytearray()
            while b'\n' not in line:
                block = os.read(0, FRAME+32)
                check(block and len(line)+len(block) <= FRAME+32, 'frame')
                line.extend(block)
            check(line.count(b'\n') == 1, 'sequence')
            self.guard()
            check(line != b'!\n', 'cancelled')
            tag = f'{self.seq}:'.encode()
            check(line.startswith(tag) and line.endswith(b'\n'), 'sequence')
            flag, body = line[len(tag):len(tag)+1], line[len(tag)+1:-1]
            check(0 < len(body) <= FRAME and body.isascii() and flag in (b'+',b'='), 'frame')
            payload.extend(body)
            check(len(payload) <= 4*PAGE//3 + 1024, 'frame_size')
            self.seq += 1
            if flag == b'=':
                break
            check(len(body) == FRAME, 'fragment')
            self.emit('more')
        value = json.loads(payload, object_pairs_hook=unique)
        check(type(value) is dict, 'object')
        return value


def deliver(port, unique, digest, text):
    """One transcript after the report. Fragment only the local wire if needed."""
    if len(wire(text)) < MAX_REPLY-256:
        port.emit('done', closed=True, part_sha256=digest, text=text)
        return
    data = text.encode('utf-8')
    checksum = sha256(data).hexdigest()
    for offset in range(0, len(data), TEXT_BLOCK):
        block = data[offset:offset + TEXT_BLOCK]
        port.emit('text_block', part_sha256=digest, text_sha256=checksum,
                  byte_offset=offset, total=len(data),
                  data=base64.b64encode(block).decode('ascii'))
        ack = port.receive(unique)
        check(set(ack) == {'text_sha256','next_byte_offset'}, 'text_ack')
        same(ack, text_sha256=checksum, next_byte_offset=offset + len(block))
    port.emit('done', closed=True, part_sha256=digest, text_sha256=checksum, total=len(data))


def operate(port, service, config, pin, language):
    sample = Path(__file__).with_name('audio_check_wide.ogg')
    service.verify(sample, PUBLIC_SHA)
    proof = run_child(service, config, 'en', port.end, lambda: (sample.read_bytes(), 35048, PUBLIC_SHA))
    anchor = canonical(proof['text'])
    check(anchor == ANCHOR, 'public_anchor')
    note = Note()

    def acquire():
        port.emit('ready', manifest=pin, language=language, lease_expires=port.expiry,
                  public_closed=True, public_sha256=PUBLIC_SHA, phrase_sha256=anchor)
        while not note.add(port.receive(service.unique)):
            port.emit('next', byte_offset=len(note.data))
        port.emit('verify', part_sha256=note.digest, byte_count=note.size)
        authorization(port.receive(service.unique), note.digest)
        port.guard()
        return note.data, note.duration, note.digest

    port.guard()
    try:
        private = run_child(service, config, language, port.end, acquire, warm=True)
    finally:
        note.data.clear()
    text = private['text']
    check(type(text) is str and text.strip() and not re.search(r'[\x00-\x08\x0b-\x1f\x7f]', text),
          'result_text')
    check(len(text) <= MAX_TRANSCRIPT and text.encode('utf-8'), 'result_size')
    port.emit('recognized', part_sha256=note.digest, metrics=private['metrics'])
    final = port.receive(service.unique)
    check(set(final) == {'verify','report'} and type(final['report']) is dict, 'final')
    authorization(final['verify'], note.digest)
    receipt(final['report'], note.digest)
    deliver(port, service.unique, note.digest, text)


def main(service_path, pin, until, language, nonce):
    check(sys.platform=='linux' and sys.flags.isolated and sys.flags.dont_write_bytecode, 'isolation')
    check(set(os.environ) <= {'LANG','LC_CTYPE','UCX_VFS_ENABLE'} and
          os.getenv('LANG')=='C.UTF-8' and os.getenv('UCX_VFS_ENABLE')=='n', 'environment')
    check(re.fullmatch('[a-f0-9]{32}', nonce) and language in ('auto','he','en'), 'binding')
    check(until.isdecimal() and time()+MIN_START < int(until) <= time()+301, 'deadline')
    port = Port(nonce, int(until))
    signal.alarm(max(1, int(port.end-monotonic())))
    check(os.ttyname(0) == os.ttyname(1), 'terminal')
    tty.setraw(0)
    check(not termios.tcgetattr(0)[3] & (termios.ECHO | termios.ICANON), 'terminal')
    resource.setrlimit(resource.RLIMIT_CORE, (0,0))
    os.closerange(3, os.sysconf('SC_OPEN_MAX'))
    here = Path(__file__).resolve().parent
    check({f.name for f in here.iterdir()} == {'dot_voice_note.py','dot_voice_whole.py',
                                               'audio_check_wide.ogg','note.sha256'}, 'installation')
    check(not here.stat().st_mode & 0o022 and not Path(service_path).stat().st_mode & 0o022,
          'installation')
    sys.path[:0] = [service_path, str(here)]
    import dot_voice_service as service
    service.seal()
    config = service.check_bundle(pin)
    operate(port, service, config, pin, language)


if __name__ == '__main__':
    def stop(*_):
        raise Refused('interrupted')
    try:
        with open(os.devnull, 'r+b') as null:
            os.dup2(null.fileno(), 2)
        for sig in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM, signal.SIGALRM):
            signal.signal(sig, stop)
        main(*sys.argv[1:])
    except BaseException as error:
        # No payload, exception details, paths, environment or transcript on error.
        code = str(error) if isinstance(error, Refused) else 'runtime'
        write(1, wire(dict(state='failed', code=code)))
        sys.exit(2)
