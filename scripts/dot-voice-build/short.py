"""Fixed one-page terminal. Launch only after independent caller/helper pin checks."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import signal
import subprocess
import sys
import termios
from time import monotonic, time
import tty


def check(value):
    if not value:
        raise ValueError('short')


def emit(data):
    line = json.dumps(data, ensure_ascii=True, separators=(',', ':'), allow_nan=False)
    check(len(line) <= 15000)
    print(line, flush=True)


class Port:
    steps = ('fixture', 'fixture', 'read', 'verify', 'verify', 'recognized')

    def __init__(self, helper, expiry):
        self.helper = helper
        self.expiry = expiry
        self.limit = monotonic() + expiry - time() - 15
        self.step = 0
        self.digest = None

    def guard(self):
        check(time() + 15 < self.expiry and monotonic() < self.limit)

    def __call__(self, event):
        self.guard()
        i = self.step
        check(i < len(self.steps))
        expected = dict(op=self.steps[i])
        if i < 2:
            expected['page'] = i
        elif i > 2:
            expected['part_sha256'] = self.digest
        check(event == expected)
        emit(dict(seq=i, **expected))
        # One nonempty physical write, one acknowledgment. Only the host
        # chooses a connector, and it never passes a raw connector envelope.
        parts = []
        for n in range(10):
            line = self.helper['receive'](0, 32768)
            self.guard()
            prefix = f'{i}:{n}:'
            check(line.startswith(prefix))
            flag, body = line[len(prefix)], line[len(prefix)+1:-1]
            check(flag in '+=' and 0 < len(body) <= 32000)
            parts.append(body)
            if flag == '=':
                break
            check(len(body) == 32000 and n < 9)
            emit(dict(seq=i, more=n+1))
        reply = json.loads(''.join(parts), object_pairs_hook=self.helper['unique'])
        check(isinstance(reply, dict))
        if i == 2:
            self.digest = reply['part_sha256']
            check(re.fullmatch('[a-f0-9]{64}', self.digest))
        self.step += 1
        return reply


def main(argv):
    folder, manifest, source, pins, helper_pin, until, lang, nonce = argv
    root, directory = Path(folder), Path(source)
    helper = directory / 'rehearse.py'
    check(helper.resolve() == helper and helper.is_file() and not helper.stat().st_mode & 0o022)
    with helper.open('rb') as stream:
        check(hashlib.file_digest(stream, 'sha256').hexdigest() == helper_pin)
    h = runpy.run_path(str(helper))
    expiry = int(until)
    check(time()+75 < expiry <= time()+301 and lang in ('en', 'he', 'auto'))
    check(re.fullmatch('[0-9a-f]{32}', nonce))
    for sig in (signal.SIGALRM, signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, h['interrupt'])
    signal.alarm(int(expiry-time()-15))
    tty.setraw(0)
    check(not termios.tcgetattr(0)[3] & (termios.ECHO | termios.ICANON))
    entry = 'dot_voice_short.mjs'
    service, script, node, allowed = h['prepare'](
        root, manifest, directory, pins, entry, 'short-pins.json')
    check(all(not set('*?,[]') & set(str(p)) for p in allowed))
    port = Port(h, expiry)
    command = [node, '--permission', '--disallow-code-generation-from-strings',
               *('--allow-fs-read='+str(p) for p in allowed),
               directory / entry, manifest, until, lang]
    caller = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, env=h['ENV'], cwd=directory,
                              start_new_session=True)
    try:
        emit(dict(op='ready', nonce=nonce, manifest=manifest, pins=pins,
                  lease_expires=expiry, language=lang))
        seen = set()
        for number, mode in enumerate(('public-v1', 'relay-v1'), 1):
            h['session'](caller, script, manifest, mode, number, seen,
                         language='en' if number == 1 else lang, callback=port, expiry=expiry)
            check(port.step == (2 if number == 1 else 6))
        result = h['request'](caller)
        check(set(result) == {'op', 'text', 'part_sha256'} and result['op'] == 'done'
              and result['part_sha256'] == port.digest and isinstance(result['text'], str)
              and result['text'].strip() and caller.wait(timeout=5) == 0 and not caller.stdout.read(1))
    finally:
        signal.alarm(0)
        h['shutdown'](caller)
        caller.stdin.close()
        caller.stdout.close()
        check(not service['reap']({}, monotonic()+h['CLEANUP']))
    port.guard()
    emit(dict(result, nonce=nonce, closed=True))


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except BaseException:
        sys.exit(2)
