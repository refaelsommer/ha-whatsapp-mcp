"""Build an independent offline schedule reader from the reviewed sealed note adapter."""
from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'tests' / 'isolated-note'
PINS = {
    'dot_voice_note.py': '9b5f834a3483db1c1d5139ef0fb1671f863157657099a351321c3d0de6d23838',
    'dot_voice_whole.py': 'b7fb1dbcb42bf05841eb037964fa86e1400e368f8cb4b72ddab4ac1acb25424e',
    'audio_check_wide.ogg': '2d6c573f05c293861d0af18856308c7fea3b775bcc79193fb2387128230bd2e5',
}


def verified(name):
    root = ROOT / 'whatsapp_mcp' if name.endswith('.ogg') else BASE
    data = (root / name).read_bytes()
    if sha256(data).hexdigest() != PINS[name]:
        raise ValueError('unreviewed source')
    return data


def replace(text, *changes):
    for old, new in changes:
        if text.count(old) != 1:
            raise ValueError('template drift')
        text = text.replace(old, new)
    return text


def whole():
    # No invocation protocol here. A local watchdog bounds this process even if
    # the schedule host disappears. A shorter grant always wins.
    text = verified('dot_voice_whole.py').decode()
    return replace(text,
        ('MAX_SECONDS = 420', 'MAX_SECONDS = 2700'),
        ('MAX_BYTES = 1280 * 1024', 'MAX_BYTES = 9 * 1024 * 1024'),
        ('Failure, MAX_LEASE_SECONDS, Result', 'Failure, Result'),
        ('MAX_RESULT_BYTES = 64 * 1024', 'MAX_RESULT_BYTES = 128 * 1024\nMAX_LEASE_SECONDS = 1800'),
        ("    require(duration_ms > 300000 or len(data) <= 1024 * 1024, 'size')\n", ''),
        ('0 < duration_ms <= MAX_SECONDS', '0 <= duration_ms <= MAX_SECONDS'),
        ('and abs(samples * 1000 - duration_ms * worker.RATE) <= worker.RATE',
         'and (duration_ms == 0 or abs(samples * 1000 - duration_ms * worker.RATE) <= worker.RATE)'),
        ('min(worker.DECODE_TIMEOUT, remaining(deadline))', 'min(120, remaining(deadline))'))


def supervisor():
    text = verified('dot_voice_note.py').decode()
    # Keep the same process lifecycle, public proof, transport and result checks.
    # Replace the invocation receipt protocol entirely. No simulated server RPC.
    protocol = Path(__file__).with_name('protocol.inc').read_text()
    text = text[:text.index('def fresh(')] + protocol + "\n\n" + text[text.index('def canonical('):]
    text = text[:text.index('PAGE_FIELDS =')] + text[text.index('class Refused'):]
    text = text[:text.index("    check(set(final)")] + '''    permission(final, note.digest, 'release')
''' + text[text.index('    deliver(port, service.unique'):]
    return replace(text,
        ('MAX_BYTES = 1280 * 1024', 'MAX_BYTES = 9 * 1024 * 1024'),
        ('MAX_CHILD_REPLY = 100 * 1024  # Escaped JSON, 8190 astral code points plus timings.',
         'MAX_CHILD_REPLY = 800 * 1024  # Worst-case escaped UTF-8 plus timings.'),
        ('MAX_TRANSCRIPT = 8190  # Includes room for the server-added robot and space.',
         'MAX_TRANSCRIPT = 128 * 1024'),
        ('<= 301000', '<= 1801000'), ('time()+301', 'time()+1801'),
        ('lease_expires=port.expiry', "mode='schedule-v1', expires=port.expiry"),
        ('authorization(port.receive(service.unique), note.digest)',
         "permission(port.receive(service.unique), note.digest, 'recognize')"),
        ("port.emit('verify', part_sha256", "port.emit('verify', duration_ms=note.duration, part_sha256"),
        ('One transcript after the report.', 'One transcript after fresh release permission.'))


def build(destination):
    items = {'dot_voice_note.py': supervisor().encode(), 'dot_voice_whole.py': whole().encode(),
             'audio_check_wide.ogg': verified('audio_check_wide.ogg')}
    index = ''.join(f'{sha256(data).hexdigest()}  {name}\n' for name, data in items.items()).encode()
    destination.mkdir(mode=0o700, exist_ok=False)
    for name, data in {**items, 'note.sha256': index}.items():
        path = destination / name
        path.write_bytes(data)
        path.chmod(0o400)
    return sha256(index).hexdigest()


if __name__ == '__main__':
    print(build(Path(sys.argv[1])))
