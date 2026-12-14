"""Pure offline r82 definition transformation. No I/O, publication or secrets in source."""
from copy import deepcopy
from hashlib import sha256
import json

BASE = '001804f2822d4d12b6b6d13158e5eaf0bc3d1808ec3de310663432d9995981c6'
PORTABLE = '5a100badb593618c7979cebde3f2d18dc0f38fa4930fdfdffd37cb5a90adb5be'
INDEX = '6694ff873eb931ee7cea652d628447c08061737aee1891a007e7ae844bcc72b4'
ARTIFACT = 'ffdb469ad3fd3afad6d87e6c57236923e0cba19f'
INTRO = """REGULAR DOT VOICE / 0.0.250
This replaces only the short recognition procedure in 5c for ordinary authorized explicit owner transcription of one audio note, including a requested translation after recognition. Preserve all existing eligible account, source, chat, trigger, owner, generation, Read, Write, original invocation, lease, checkpoint, deduplication and delivery restrictions. No member expansion. SHORT1, SHORT2, NOTE1, NOTE2 and NOTE3 are retired. Never process those trial selectors or reuse any prior event. No special keyword, pilot journal, release-date test or extra message_context lookup for ordinary requests.
Start once under the normal authenticated lane. Bind its verified original request and exact source audio. Keep original account-qualified handles and all original accepted fields, including paired bindings where required. Require current designated execution before and after each operation and final release. No alternate route, provider, external ASR or replay. This fixed worker replaces the earlier startup and manifest for this procedure only. Keep unrelated behavior unchanged."""
PAGES = """F. Staged read part 0, byte_offset 0, byte_limit 196608 under the same original invocation. Omit window, whole and early_note. Poll only explicit processing/TRANSCRIPTION_PREPARING without bytes using valid retry_after_seconds and current expiry within deadline. Never retry uncertain calls. Require text metadata agreeing with structured data except audio_base64. If the first authorized response declares multiple parts, close the unused short worker before any handoff. Preserve that response for the existing authorized long procedure only if supported under the same original job, window and cursor without a second start, preflight or duplicate read. Otherwise finish with a truthful unsupported-length status.
For one part require exactly part=0, parts=1, part_start_ms=0, integer part_end_ms 1..300000, mime_type=audio/ogg, gaps=0, fresh integer lease_expires, integer part_bytes 1..1048576, part_sha256, byte_offset matching cursor, byte_count=min(196608,part_bytes-cursor), chunk_sha256, audio_base64 and part_complete boolean matching exact end. Only nonfinal pages additionally require next_byte_offset=cursor+byte_count. Verify canonical Base64, actual decoded length and SHA-256 per page. Require invariant metadata and full digest, at most six pages, no gaps or duplicates. Forward only checked pages to the sealed supervisor. Require exact nonce and next sequence with next and matching byte_offset before each continuation read on the same part. Independently verify assembled length and SHA-256 before granting recognition. Never recognize separately per page. No raw media in files, logs or replies."""
FINISH = """H. Only after checked closure and current authorization, use the existing 5c text, language, translation, length and delivery rules. Never silently truncate. Finish once on the original account and chat with its original checkpoint revision and release. Require verified reply receipt, completion reaction, parent completion and lease release. Preserve the original failure disposition and reconcile uncertainty without resend. Log bounded stage timings and categories only."""


def digest(value):
    return sha256(value.encode('utf-8')).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def candidate(base):
    if digest(canonical(base)) != PORTABLE or digest(base['instructions']) != BASE:
        raise ValueError('unexpected baseline')
    result = deepcopy(base)
    lines = base['instructions'].split('\n')
    old = result['extensions']['dot_note2_self_r82']
    binding = {k:v for k,v in old.items() if k not in
               ('action_key','activation_time_kind','selector','source_git','spec_sha256')}
    binding.update(app=old['app']+'-regular-ffdb469a', index_sha256=INDEX,
                   artifact_git=ARTIFACT, release='regular-ffdb469a', profile='staged-0.0.250-owner')
    command = lines[101].replace(' '+old['app']+' ', ' '+binding['app']+' ').replace(old['index_sha256'], INDEX)
    if not (lines[95].startswith('R82 NOTE2:') and binding['app'] in command and INDEX in command
            and lines[103].startswith('E.') and lines[105].startswith('G.')):
        raise ValueError('unexpected layout')
    launch = lines[100].replace('original Person A', 'original account-qualified')
    delta = '\n'.join([INTRO, launch, command, lines[102], lines[103], PAGES, lines[105], FINISH, ''])
    binding['spec_sha256'] = digest(delta)
    result['extensions']['dot_regular_voice_v1'] = binding
    result['instructions'] = '\n'.join(lines[:95]+[delta])
    return result
