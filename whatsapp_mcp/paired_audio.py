"""Transcribe only the audio selected by an accepted owner event."""
from contextlib import closing
from hashlib import sha256
import json
import re
import subprocess
import archive_client
from voice_audio import LIMIT_SCHEMA, CHUNK_BYTES, WHOLE_MAX_SECONDS
from voice_stages import MAX_WINDOW_PARTS

from assignments import require_owner
from chat_alias import alias_for_chat
from automation_schema import MAX_STORED_COUNTER, tool, validate
from context_repository import awaiting_activation
from invocation_identity import invocation_action_key, require_active_owner
from invocation_provider import MESSAGE_ID
from responder_context import caller


DIRECT_TOOL = 'get_invocation_audio'
NOTE_CONTROLS = ('prepare_note', 'cancel_note')


def direct_schema(common, *, short_self=False):
    entry = tool(DIRECT_TOOL,
        'Retrieve the exact owner quote or direct reaction audio as playable Ogg/Opus, no speech recognition. '
        'Use the accepted invocation fields including its source message_id. Start at part 0. Only if you can '
        'verify structuredContent.audio_base64 locally, follow next_byte_offset as byte_offset on the same part, '
        'verify chunk_sha256 then part_bytes and part_sha256 before decoding. Reset byte_offset on next_part. '
        'For an explicit transcription request, call progress_action=preflight once after accepted owner '
        'start before private runtime checks, without part, offsets or digest. Notice only, no audio or renewal. '
        'Require state=preflight, then verify the private runtime before reading. '
        'For staged notices use progress_action=read on every read. Only these reads accept window, '
        'the maximum number of outstanding parts (default 1). Keep the same window on all reads, '
        'including continuations. For each fully released part use verify '
        'with part and part_sha256 to check current access without consuming bytes, renewing or advancing. '
        'Require state=authorized. After locally recognizing each verified '
        'part report recognized with its part and part_sha256 in order before advancing the window. For an isolated failure '
        'on a fully verified part report gap with that same part and digest and failure_stage decode or '
        'recognition. Continue only after state=reported, label gaps in the final reply. Report stopped '
        'on terminal local failure or translating after all parts if translation starts. Reports return '
        'the accepted part and part_sha256 plus completed and gaps counts, never audio. '
        'On state=processing wait retry_after_seconds and repeat this part. On failed or missing audio stop. '
        'Never send audio, encoding or credentials in the answer.',
        {**common, 'event_ref':dict(type='string',pattern='^[0-9a-f]{32}$')})
    entry['inputSchema']['properties'].update(
        progress_action=dict(type='string',enum=['preflight','read','verify','recognized','gap','translating','stopped']),
        failure_stage=dict(type="string",enum=["transfer","decode","recognition"]),
        part_sha256=dict(type='string',pattern='^[0-9a-f]{64}$'))
    entry['inputSchema']['properties']['byte_limit'] = LIMIT_SCHEMA
    entry['inputSchema']['properties']['byte_offset'] = dict(type='integer',minimum=0,default=0)
    entry['inputSchema']['properties']['part'] = dict(type='integer',minimum=0,maximum=19,default=0)
    entry['inputSchema']['properties']['window'] = dict(type='integer',minimum=1,maximum=MAX_WINDOW_PARTS,default=1,
        description='Only for progress_action=read. Omit on preflight, verification and reports.')
    entry['inputSchema']['properties']['whole'] = dict(type='boolean', enum=[True],
        description=f'For one recording up to {WHOLE_MAX_SECONDS} seconds use whole=true on every staged read, '
                    'part 0 and window 1. Follow next_byte_offset until part_complete. The response '
                    'omits window. Verify before recognition and again before reporting the full digest. '
                    'Omit whole on all other operations. Never switch modes within a job.')
    if short_self:
        entry['inputSchema']['properties']['progress_action']['enum'].extend(NOTE_CONTROLS)
        entry['inputSchema']['properties']['early_note'] = dict(type='boolean', enum=[True],
            description='Only for an accepted prepare_note. Include on every whole=true read, '
                        'verify and recognized for part 0. Never switch modes.')
        entry['description'] += (
            ' For a fresh native SELF owner explicitly requesting transcription of one quoted short note, '
            'after confirmed preflight, prepare_note reserves bounded server preparation without returning '
            'bytes or renewing. Require state=note_accepted. Verify the host before reading. '
            'Cancel with cancel_note under the original authorization. Both controls omit part, ranges, '
            'digest, window, whole and early_note. Never retry an uncertain call.')
    entry['annotations'] = {'readOnlyHint': False}
    return entry


TOOL = 'transcribe_message'
NATIVE_TOOL = 'transcribe_invocation_audio'


def schema(common, *, native=False):
    entry = tool(NATIVE_TOOL if native else TOOL,
        'Transcribe only the same-chat quoted audio or direct audio reaction target from a fresh '
        'preparing owner start. Copy its chat_jid, message_id (invocation source, never the audio ID), '
        'event_ref, executor_token and epoch. Requires current media access. Language is spoken language. May post progress in this chat. '
        'On TRANSCRIPTION_PREPARING wait retry_after_seconds and poll identical arguments only within '
        'the live lease. state=failed is terminal: explain failed_stage and error_code, no retry. Up to 45 minutes. If next_offset is present pass it as offset on the same call. Returns transcript text, language and audio message_id, never media bytes.',
        {**common, 'event_ref':dict(type='string',pattern='^[0-9a-f]{32}$')})
    entry['inputSchema']['properties']['language'] = dict(type='string',enum=['auto','en','he'],default='auto')
    entry['inputSchema']['properties']['offset'] = dict(type='integer',minimum=0)
    entry['annotations'] = {'readOnlyHint': False}
    return entry


def audio_source(verified, event_ref, kind):
    """Bind the verified selection at start. Never redirect to a different quote on a later poll."""
    if not event_ref:
        return None, None
    quote = verified.get('reply_to') or {}
    direct = verified.get('target_message') or {}
    if kind == 'reaction' and direct.get('media_type') == 'audio':
        origin, mid = 'reaction', direct.get('id')
    elif quote.get('status') == 'available' and quote.get('media_type') == 'audio':
        origin, mid = 'quote', quote.get('message_id')
    else:
        return None, None
    if not isinstance(mid,str) or not MESSAGE_ID.fullmatch(mid):
        return None, None
    # Store a digest only, alongside the existing action’s exact account, chat and epoch fence.
    binding = [caller.get(), event_ref, verified.get('owner_reply_scope','native'), origin, mid]
    return mid, sha256(json.dumps(binding,separators=(',',':')).encode()).hexdigest()


def early_request(args):
    return args.get('progress_action') in NOTE_CONTROLS or args.get('early_note') is True


def note_intent(text, names):
    """A small affirmative subset for speculative preparation. Other requests stay ordinary."""
    if not isinstance(text, str) or len(text) > 256:
        return False
    text = ' '.join(text.casefold().split())
    for name in sorted((n.strip().casefold() for n in names if n.strip()), key=len, reverse=True):
        if text.startswith(name) and text[len(name):len(name)+1] in (' ', ',', ':'):
            text = text[len(name):].lstrip(' ,:')
            break
    return bool(re.fullmatch(
        r'(?:(?:please )?transcribe (?:the|this) (?:short )?(?:recording|voice note|voice message|audio)'
        r'|(?:בבקשה )?תמלל (?:לי )?את (?:ההקלטה|ההודעה הקולית)(?: הקצרה| הזאת)?)'
        r'(?: please| בבקשה)?[.!?]?', text))


def execute(accounts, workers, ref, generation, args, common, scope, source_verifier, provider, enrolled, token, *, direct=False):
    from voice_service import transcribe_authorized
    from voice_progress import make_voice_progress, note_claimed, trace_notice
    short_self = ref == 'person-a' and not enrolled and caller.get() == 'dot'
    entry = direct_schema(common, short_self=short_self) if direct else schema(common,native=not enrolled)
    validate(args, entry['inputSchema'], entry['name'])
    progress_action = args.get('progress_action')
    early = early_request(args)
    if early and not (direct and short_self):
        raise ValueError('Invalid early note route')
    if 'early_note' in args and not (args['early_note'] is True and args.get('part') == 0 and (
            progress_action == 'read' and args.get('whole') is True or progress_action in ('verify', 'recognized'))):
        raise ValueError('Invalid early note request')
    if 'whole' in args and (not direct or progress_action != 'read'
                            or args.get('part', 0) != 0 or args.get('window', 1) != 1):
        raise ValueError('Invalid whole audio request')
    if 'window' in args and (not direct or progress_action != 'read' or not 1 <= args['window'] <= MAX_WINDOW_PARTS):
        raise ValueError('Invalid audio window')
    if progress_action in ('preflight', *NOTE_CONTROLS) and any(field in args for field in ('part','byte_offset','byte_limit')):
        raise ValueError('Unexpected preflight arguments')
    if progress_action == 'gap' and args.get('failure_stage') not in ('decode', 'recognition'):
        raise ValueError('Invalid audio gap')
    if 'failure_stage' in args and progress_action not in ('stopped','gap'):
        raise ValueError('Unexpected failure stage')
    if progress_action in ('verify','recognized','gap','translating','stopped'):
        if ('part' not in args or not re.fullmatch('[0-9a-f]{64}',args.get('part_sha256',''))
                or 'byte_offset' in args or 'byte_limit' in args):
            raise ValueError('Invalid audio report')
    elif 'part_sha256' in args:
        raise ValueError('Unexpected audio digest')
    chat, source, event_ref = args['chat_jid'], args['message_id'], args['event_ref']
    if (chat not in scope or not MESSAGE_ID.fullmatch(source) or not re.fullmatch('[0-9a-f]{32}',event_ref)
            or not 0 < args['epoch'] <= MAX_STORED_COUNTER or len(args['executor_token']) < 32
            or (enrolled and scope[chat]['automation'] != 'owner-phone-' + ref)):
        raise ValueError('Invalid enrolled audio invocation')

    def fence(*, with_expiry=False):
        with closing(accounts.connect()) as db:
            db.execute('BEGIN')
            key = scope[chat]['automation']
            require_owner(db,key)
            action = require_active_owner(db,ref,generation,key,args)
            row = db.execute("""SELECT e.kind,e.source_time,d.audio_binding,d.language
                FROM invocation_event_refs e JOIN invocation_delivery d ON d.action=?
                WHERE e.ref=? AND e.account=? AND e.generation=? AND e.chat=? AND e.message_id=?""",
                (action,event_ref,ref,generation,chat,source)).fetchone()
            if enrolled and not db.execute('SELECT 1 FROM owner_auto_phones WHERE target=? AND generation=?',
                                           (ref,generation)).fetchone():
                raise ValueError('Inactive enrollment')
            if (not row or not row[2] or awaiting_activation(db)
                    or action != invocation_action_key(ref,generation,chat,source,row[:2])):
                raise ValueError('Active enrolled audio invocation required')
            if early and row[0] != 'new':
                raise ValueError('Fresh owner note required')
            if not early and short_self and note_claimed(db,ref,generation,chat,source,event_ref):
                raise ValueError('Note already reserved')
            if with_expiry:
                # Same transaction as require_active_owner. Never accept a client deadline.
                lease = db.execute("""SELECT r.expires FROM invocation_delivery d
                    JOIN automation_runtime r ON r.key=d.automation AND r.epoch=d.epoch
                    WHERE d.action=? AND d.epoch=? AND r.expires>unixepoch()""",
                    (action,args['epoch'])).fetchone()
                if not lease:
                    raise ValueError('Missing note lease')
                return action, args['epoch'], lease[0]
            return row

    def selection(attachment=None):
        kind, stamp, binding, language = fence()
        event, verify = source_verifier(chat, source, event_ref, owner_context=True, retire_obsolete=False, voice_args=args)
        if event[:2] != (kind, stamp):
            return None
        verified = verify() if attachment is None else verify(voice_attachment=attachment)
        if not verified.get('verified'):
            return None
        mid, digest = audio_source(verified, event_ref, kind)
        if early and (verified.get('note_intent') is not True or mid == source):
            return None
        if digest == binding and fence() == (kind, stamp, binding, language):
            return (mid, language), verified.get('voice_attachment_kind')

    try:
        if early and archive_client.paired_identity(workers.storage, ref) != chat:
            return dict(error_code='AUDIO_SOURCE_UNAVAILABLE')
        first = selection()
        note_scope = fence(with_expiry=True) if early and first else None
    except (ValueError, OSError, subprocess.SubprocessError):
        first = None
    if not first:
        return dict(error_code='AUDIO_SOURCE_UNAVAILABLE')

    selected, _ = first

    def check_access():
        try:
            current = selection()
            if current and current[0] == selected:
                return None
        except ValueError:
            pass
        return 'AUDIO_SOURCE_UNAVAILABLE'

    from voice_window import renew
    def extend():
        return renew(accounts, ref, generation, scope[chat]['automation'], args)

    mid, language = selected
    def checked_media():
        # Rebind the original quote/reaction on every check. The attachment
        # observation is usable only under this same fresh source and fence.
        try:
            current = selection(mid)
            if current and current[0] == selected:
                return current[1], None
        except ValueError:
            pass
        return None, 'AUDIO_SOURCE_UNAVAILABLE'

    from worker_policy import voice_notices_enabled
    if not voice_notices_enabled(workers.profiles.get(ref,{})):
        trace_notice('fixture_restricted')
        notify = None
    else:
        notify = make_voice_progress(accounts, provider, ref, generation, chat, source, event_ref, language, check_access,
                                     direct=direct, **({'early_note': True} if early else {}))
    return transcribe_authorized(accounts, workers, ref, generation, chat, mid, args.get('language','auto'),
                                 check_access, notify=notify, event_ref=event_ref, renew=extend, offset=args.get("offset",0),
                                 alias=alias_for_chat(token, ref, generation, chat), part=args.get("part",0) if direct else None,
                                 byte_offset=args.get("byte_offset",0), byte_limit=args.get("byte_limit",CHUNK_BYTES),
                                 progress_action=progress_action, part_digest=args.get("part_sha256"),
                                 failure_stage=args.get("failure_stage"),
                                 **({'note_scope': note_scope} if early else {}),
                                 **({'checked_media': checked_media} if direct and progress_action else {}),
                                 **({'whole': True} if 'whole' in args else {}),
                                 **({'window': args['window']} if 'window' in args else {}))
