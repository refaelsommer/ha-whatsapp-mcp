"""Transcribe only the audio selected by an accepted owner event."""
from contextlib import closing
from hashlib import sha256
import json
import re
from voice_audio import LIMIT_SCHEMA, CHUNK_BYTES
from voice_stages import MAX_WINDOW_PARTS

from assignments import require_owner
from chat_alias import alias_for_chat
from automation_schema import MAX_STORED_COUNTER, tool, validate
from context_repository import awaiting_activation
from invocation_identity import invocation_action_key, require_active_owner
from invocation_provider import MESSAGE_ID
from responder_context import caller


DIRECT_TOOL = 'get_invocation_audio'
PROGRESS_TOOL = 'invocation_audio_progress'


def progress_schema(common):
    from voice_progress import FAILURE_STEPS
    entry = tool(PROGRESS_TOOL,
        'Report measured local recognition progress for the active owner audio invocation. '
        'Copy the original start fields. Begin downloading at 0, reach 100, then transcribing at 0 through 100. '
        'Use percent in multiples of 5 only on those stages. Before invocation_finish and while authorized, '
        'close the existing notice with done (all recognition reports accepted, no gaps), failed (optional '
        'reason code), or cancelled. Omit percent on terminal stages. No renewal, cancellation of work or '
        'final reply. Finish once with invocation_finish.',
        {**common, 'event_ref':dict(type='string',pattern='^[0-9a-f]{32}$'),
         'stage':dict(type='string',enum=['downloading','transcribing','failed','done','cancelled'])})
    entry['inputSchema']['properties'].update(
        percent=dict(type='integer',enum=list(range(0,101,5)), description='Required for downloading and transcribing only.'),
        reason=dict(type='string',enum=list(FAILURE_STEPS),description='Only for failed. Defaults to PROCESSING_FAILED.'))
    entry['annotations'] = {'readOnlyHint':False}
    return entry


def direct_schema(common):
    entry = tool(DIRECT_TOOL,
        'Retrieve owner quoted audio, quoted video with an explicit transcription or summary request, '
        'direct reaction audio/video, or a direct video with an explicit transcription '
        'caption (source_media_type=video). MP4 up to 45 minutes and 800 MiB. Only playable Ogg/Opus '
        'audio is returned for local recognition. NO_AUDIO_STREAM is terminal. '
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


def video_command(row, names):
    """Require a command in the owner request, never in quoted content."""
    if row.get('from_me') is not True or not isinstance(row.get('text'), str):
        return False
    text = row['text'].strip()
    for name in sorted((n.strip() for n in names if n.strip()), key=len, reverse=True):
        if text[:len(name)].casefold() == name.casefold() and not text[len(name):len(name)+1].isalnum():
            command = text[len(name):].lstrip(' ,:.-!?،\t\r\n')
            command = re.sub(r'^(?:please|בבקשה|נא)[,\s]+', '', command, flags=re.I)
            if re.match(r'(?:transcribe|תמלל[וי]?|תתמלל[וי]?|לתמלל|תמלול)\b', command, re.I):
                return True
            # Summary intent applies only to replies. _selection separately verifies
            # the available video target and binds its exact ID on every read.
            return bool(row.get('reply_to') and QUOTED_SUMMARY.match(command))
    return False


QUOTED_SUMMARY = re.compile(
    r'(?:(?:(?:can|could|would) you (?:please )?)?(?:summari[sz]e|give me a (?:short |brief )?summary)'
    r'|(?:(?:אפשר|תוכל[י]?|את[ה]? יכול[ה]?)\s+(?:בבקשה\s+)?)?'
    r'(?:ת?סכ(?:ם|מי|מו)|לסכם|(?:תן|תני|תעשה|תעשי|תכין|תכיני)\s+(?:לי\s+)?(?:סיכום|תקציר)'
    r'|(?:סיכום|תקציר)(?=\s+(?:קצר|של|בבקשה|בעברית)\b|[.!?]?$)))\b',
    re.I,
)


def _selection(verified, event_ref, kind):
    """Bind the verified selection at start. Never redirect to a different quote on a later poll."""
    if not event_ref:
        return None, None, None
    quote = verified.get('reply_to') or {}
    direct = verified.get('target_message') or {}
    if kind == 'reaction' and direct.get('media_type') in ('audio', 'video'):
        media = direct['media_type']
        origin, mid = 'reaction', direct.get('id')
    elif quote.get('status') == 'available' and (quote.get('media_type') == 'audio'
            or (kind in ('new','edit') and verified.get('video_command') and quote.get('media_type') == 'video')):
        media = quote['media_type']
        origin, mid = 'quote', quote.get('message_id')
    elif kind in ('new','edit') and not quote and verified.get('source_media_type') == 'video':
        origin, mid, media = 'caption', verified.get('source_video_id'), 'video'
    else:
        return None, None, None
    if not isinstance(mid,str) or not MESSAGE_ID.fullmatch(mid):
        return None, None, None
    # Store a digest only, alongside the existing action’s exact account, chat and epoch fence.
    binding = [caller.get(), event_ref, verified.get('owner_reply_scope','native'), origin, mid]
    if media == 'video':
        binding.append(media)
    return mid, sha256(json.dumps(binding,separators=(',',':')).encode()).hexdigest(), media


def audio_source(verified, event_ref, kind):
    mid, digest, _ = _selection(verified, event_ref, kind)
    return mid, digest


def execute(accounts, workers, ref, generation, args, common, scope, source_verifier, provider, enrolled, token, *, direct=False, local=False):
    from voice_service import transcribe_authorized
    from voice_progress import make_voice_progress, trace_notice
    entry = progress_schema(common) if local else direct_schema(common) if direct else schema(common,native=not enrolled)
    validate(args, entry['inputSchema'], entry['name'])
    if local and (('percent' in args) != (args['stage'] in ('downloading','transcribing'))
                  or ('reason' in args and args['stage'] != 'failed')):
        raise ValueError('Invalid progress stage fields')
    progress_action = args.get('progress_action')
    if 'window' in args and (not direct or progress_action != 'read' or not 1 <= args['window'] <= MAX_WINDOW_PARTS):
        raise ValueError('Invalid audio window')
    if progress_action == 'preflight' and any(field in args for field in ('part','byte_offset','byte_limit')):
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

    def fence():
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
            return row

    def selection():
        kind, stamp, binding, language = fence()
        event, verify = source_verifier(chat, source, event_ref, owner_context=True, retire_obsolete=False, voice_args=args)
        if event[:2] != (kind, stamp):
            return None
        verified = verify()
        if not verified.get('verified'):
            return None
        mid, digest, media = _selection(verified, event_ref, kind)
        if digest == binding and fence() == (kind, stamp, binding, language):
            return mid, language, media == 'video'

    try:
        selected = selection()
    except ValueError:
        selected = None
    if not selected:
        return dict(error_code='AUDIO_SOURCE_UNAVAILABLE')

    def check_access():
        try:
            if selection() == selected:
                return None
        except ValueError:
            pass
        return 'AUDIO_SOURCE_UNAVAILABLE'

    from voice_window import renew
    def extend():
        return renew(accounts, ref, generation, scope[chat]['automation'], args)

    mid, language, video = selected
    if video and not (direct or local):
        return dict(error_code='UNSUPPORTED_AUDIO_FORMAT')
    media_options = {'video': True} if video else {}
    from worker_policy import voice_notices_enabled
    if not voice_notices_enabled(workers.profiles.get(ref,{})):
        trace_notice('fixture_restricted')
        notify = None
    else:
        notify = make_voice_progress(accounts, provider, ref, generation, chat, source, event_ref, language, check_access, direct=direct)
    if direct and caller.get() == 'grok':
        # Grok measures local stages. Never interleave the Dot part notices.
        if progress_action == 'preflight':
            def initial_notice(verify):
                result = notify(0, local_stage='downloading', verify=verify) if notify else {}
                return dict(state='preflight', notice_confirmed=result.get('ok') is True)
            return transcribe_authorized(accounts, workers, ref, generation, chat, mid, 'auto',
                check_access, alias=alias_for_chat(token, ref, generation, chat), event_ref=event_ref,
                local_notice=initial_notice, **media_options)
        notify = None
    if local:
        if not notify:
            return dict(error_code='AUDIO_NOTICE_UNAVAILABLE')
        def local_notice(verify):
            if args['stage'] == 'done' and not workers.voice_jobs.recognition_complete(
                    ref, workers.running.get(ref), generation, chat, mid, event_ref):
                return dict(error_code='AUDIO_PROGRESS_INVALID')
            return notify(args.get('percent'), local_stage=args['stage'], reason=args.get('reason'), verify=verify)
        return transcribe_authorized(accounts, workers, ref, generation, chat, mid, 'auto',
            check_access, alias=alias_for_chat(token, ref, generation, chat), event_ref=event_ref,
            **media_options, local_notice=local_notice)
    return transcribe_authorized(accounts, workers, ref, generation, chat, mid, args.get('language','auto'),
                                 check_access, notify=notify, event_ref=event_ref, renew=extend, offset=args.get("offset",0),
                                 alias=alias_for_chat(token, ref, generation, chat), part=args.get("part",0) if direct else None,
                                 byte_offset=args.get("byte_offset",0), byte_limit=args.get("byte_limit",CHUNK_BYTES),
                                 progress_action=progress_action, part_digest=args.get("part_sha256"),
                                 failure_stage=args.get("failure_stage"), **media_options,
                                 **({'extended_dot':True} if direct and not enrolled and caller.get()=='dot'
                                    and progress_action=='read' and args.get('window',1)==1 else {}),
                                 **({'window': args['window']} if 'window' in args else {}))
