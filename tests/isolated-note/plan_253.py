"""In-memory paired upgrade for paused r83. No reads from any account or writes."""
from copy import deepcopy
from hashlib import sha256
import json

BASE = '76af4c8bdc5b959ec6fe0d67a2639c098dcaa4ca71fdb12208b15451e021d917'
INDEX = '67c8b257ab98705ba1259e66d3ce0379786651d285b1d8ff8cb52f6add68c395'
APPENDIX = '35f5ccc0a5daf61e7a0440b66cce6b737482ff7ab29d971fde041a8e27ed36af'


def digest(text):
    return sha256(text.encode()).hexdigest()


def plan(native, portable, appendix, verified_new_app):
    """Caller verifies the new immutable app and revision before planning."""
    if digest(native) != BASE or native != portable['instructions'] or digest(appendix) != APPENDIX:
        raise ValueError('baseline')
    if not verified_new_app.startswith('/') or any(c not in
            '/abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-' for c in verified_new_app
            ) or '..' in verified_new_app.split('/'):
        raise ValueError('app path')
    result = deepcopy(portable)
    old = result['extensions']['dot_regular_voice_v1']
    if verified_new_app == old['app'] or 'dot_native_note_253' in result['extensions']:
        raise ValueError('installation')
    start, marker, voice = native.partition('REGULAR DOT VOICE / 0.0.250')
    launch = old['app'] + ' ' + old['index_sha256']
    if not marker or voice.count(launch) != 1:
        raise ValueError('launcher')
    new_launch = verified_new_app + ' ' + INDEX
    scope = ('\nX means verified 0.0.253 native Dot A/B owner default staged reads only. '
             'Select X before duration is known. No fallback. Other routes including paired retain all prior limits.\n')
    new = voice
    for src, dst in (
        (launch,launch+'\nFor X only replace final app and index above with '+new_launch),
        ('1..300000','1..300000 (X: 1..420000)'),
        ('1..1048576','1..1048576 (X over 300000 ms: 1..1310720)'),
        ('at most six pages','at most six pages (seven only for X over 300000 ms)'),
        ('Require matching done/closed=true/session/nonce/seq/digest, actual clean text,',
         'For X only: ' + appendix.split('\n\n')[-1].strip() + ' Require matching done/closed=true/session/nonce/seq/digest, actual clean assembled text,'),
        ('Never silently truncate.', 'Only for X one fully recognized gap-free stream over 300000 through 420000 ms with verified receipt, replace the reply limit with 8192 Unicode code points including robot and space, synchronous only. Never silently truncate.')):
        if new.count(src) != 1:
            raise ValueError('rule drift')
        new = new.replace(src,dst)
    result['extensions']['dot_native_note_253'] = dict(old,app=verified_new_app,
        index_sha256=INDEX, artifact_git='19504a1c876532770f150e1e04a12cedea118b60',
        profile='staged-0.0.253-native-owner', release='native-19504a1c',spec_sha256=APPENDIX)
    proposed = start + marker + scope + new
    if len(proposed.encode()) > 65535:
        raise ValueError('native size')
    result['instructions'] = proposed
    if len(json.dumps(result,ensure_ascii=False,sort_keys=True).encode())>262144:
        raise ValueError('portable capacity')
    return proposed, result
