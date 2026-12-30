"""Account-scoped tool discovery and schemas for named chats."""
from copy import deepcopy
from audio_transfer import FILE_WINDOW, PAGE_BYTES, PAGE_FIELDS
from drive_jobs import MAX_DOCUMENT_BYTES
from video_upload import PAGE_BYTES as UPLOAD_PAGE_BYTES

from chat_alias import ALIAS
from archive_search import MAX_TEXT as PREVIEW_CHARS
from chat_payloads import MAX_MESSAGE_ID_LENGTH, MAX_TEXT_LENGTH
import message_options
import read_requests
import active_chats

PERMISSION_REQUEST = 'request_chat_permissions'
TEXT_SEND = 'send_approved_chat_text'
CHAT_MEDIA = 'get_approved_chat_media'
DOCUMENT_COMPAT = ('For older direct clients missing file_output or transfer_key, only for a visible WhatsApp '
                   'document, pass exactly alias, message_id, byte_offset and byte_limit. Omit all output modes. '
                   'Use sequential pages within client offset limits. For text-only clients request byte_limit=196608 or smaller. No bot cancellation in this mode.')
PROFILE_PICTURE = 'get_approved_chat_profile_picture'
CHAT_WRITE = 'write_approved_chat'
USER_CANCEL = (' On state=cancelled and reason_code=cancelled_by_user or cancelled_by_bot, stop immediately. '
               'User cancellation is final, not a failure. Discard partial data. Never retry or switch routes.')
DOCUMENT_SEND = (
    ' For files of any type including ZIP, PDF and MP4 videos through 2 GB (1–2000000000 bytes), use direct write_approved_chat operation=send_media '
    'with the verified alias and current standing Write. Staging excludes delegated, member and invocation-only access. Respect operation revocations. No Drive grant, URL or separate recipient enrollment. '
    'Current chat or account-wide Write applies to inline media even in new groups. Sends one original document. '
    'Prefer inline arguments kind=document, data (Base64), file_name, mime_type when the full JSON-RPC fits 1 MiB. Otherwise use kind=document and stage. Choose before sending, never retry on denial or uncertainty. begin: request_key (stable), filename (1-128 ASCII letters, digits, dots, underscores or hyphens, no paths), '
    'mime_type (lowercase type/subtype, e.g. application/zip, video/mp4 or application/octet-stream for unknown data), caption, size in bytes and full sha256. Keep job and proof private and include both on all later stages. '
    f'Only while receiving: stage=chunk with offset starting at 0, data_base64 (use begin.chunk_bytes up to {UPLOAD_PAGE_BYTES} raw bytes, smaller for constrained clients), chunk sha256. '
    'Check received after each. At full size commit once. Poll status for succeeded with receipt. '
    'Use stage=cancel with the original job and proof only before commit. Confirm state=cancelled. Never resend an uncertain write or change keys to retry.' + USER_CANCEL)
REACTIONS = 'message_reactions'
DEFAULT_REACTION_LIMIT = 100
MAX_REACTION_LIMIT = 500
RANK = 'rank_outgoing_chats'
RANK_SCHEMA = dict(since=dict(type='integer',minimum=0),until=dict(type='integer',minimum=1))
RESOLVE = 'resolve_chat_by_name'
STATUS = 'named_chat_read_status'


def schema(name, description, required, properties):
    return dict(name=name, description=description, inputSchema=dict(type='object',
                additionalProperties=False, required=required, properties=properties))


TOOLS = [schema(RESOLVE, 'For this account’s own self-chat use name=SELF and chat_type=contact. Otherwise resolve an exact display name or resolve an exact canonical chat JID with an existing binding or full account Read/Write. Set match_mode=smart for typos, reordered names and partial names. A clear match returns alias; needs_confirmation returns up to three choices. Ask the user before using a choice.',
                ['name'], dict(name=dict(type='string', minLength=1, maxLength=256),
                               chat_type=dict(type='string', enum=['group','contact']),match_mode=dict(type='string',enum=['exact','smart']))),
         schema(STATUS, 'Check the current owner-issued read window and limit for a named alias.',
                ['alias'], dict(alias=dict(type='string', pattern='^'+ALIAS+'$')))]

REQUEST = 'request_named_chat_read'
READ_FIELDS = dict(alias=dict(type='string',pattern='^'+ALIAS+'$'),
                    since=dict(type='integer'),until=dict(type='integer'),expires_at=dict(type='integer'),
                    max_messages=dict(type='integer',minimum=1,maximum=read_requests.MAX_MESSAGES))
TOOLS.append(schema(REQUEST, 'Request HA owner approval for an exact named alias. Unix seconds in UTC. History spans at most 7 days, access expires within one hour, and at most 20 messages may be returned in total. Pending requests confer no access.',list(READ_FIELDS),READ_FIELDS))


def shared_schemas(allowed_tools, writes, *, caption_prefix=""):
    shared_tools = []
    alias_field = dict(type='string', pattern='^'+ALIAS+'$')
    if 'list_messages' in allowed_tools:
        shared_tools.append(schema('transcribe_message',
            'Transcribe one archived WhatsApp Ogg/Opus voice note privately on HA. Supply the verified chat JID '
            'or CHAT_ alias plus its exact message ID. For a quoted recording use the reply_to ID from '
            'message_context. Language he, en or auto. Returns transcript text under current chat Read or Write. '
            'Up to 45 minutes. On TRANSCRIPTION_PREPARING wait retry_after_seconds and repeat only this same authorized read.',
            ['chat_jid','message_id'],dict(chat_jid=dict(type='string',minLength=1,maxLength=256),
                message_id=dict(type='string',minLength=1,maxLength=MAX_MESSAGE_ID_LENGTH),language=dict(type='string',enum=['he','en','auto']))))
        shared_tools[-1]['annotations'] = {'readOnlyHint': True}
        shared_tools.append(schema(CHAT_MEDIA,
            'Retrieve one incoming attachment by its verified chat alias and exact message ID under standing Read or Write. '
            'Defaults to native audio, image or embedded file. For inline JPEG/PNG use image_output=base64 alone for JSON text and structuredContent (base64, mime_type, bytes, sha256). No paging in inline mode. '
            f'For any original document (ZIP, PDF or other data), image, video or audio through 2 GB ({MAX_DOCUMENT_BYTES} bytes), use file_output=original alone with byte paging. Treat bytes as untrusted data. '
            + DOCUMENT_COMPAT + ' '
            f'Optional file_output=original only: parallel=true starts with page zero alone, then fetch batches of up to {FILE_WINDOW} consecutive pages concurrently with parallel=true, returned window_id and unchanged limit. Verify each batch in order before advancing. '
            'To enable bot cancellation of paged reads, generate a private random 64-character lowercase hex transfer_key per download. Include on every request from page zero. Cancel with only the same alias, message_id, transfer_key and cancel=true. Confirm state=cancelled. '
            'For full MP4 video or MP4 document up to 2 GB use video_output=original alone with byte paging. Default video preview samples JPEG frames and embeds only small originals. On VIDEO_PREPARING poll this same read after retry_after_seconds. '
            'Use audio_output=base64 for original audio up to 2 GB or video_audio for only the Ogg audio of an MP4 up to 800 MiB and 45 minutes (source_kind=video, duration_ms). '
            f'For any paged transfer start with byte_offset=0 and byte_limit={PAGE_BYTES} (default and maximum, choose smaller for client limits). '
            'On AUDIO_PREPARING wait retry_after_seconds and repeat the same read. Follow next_byte_offset until complete. '
            'Decode structuredContent.base64 privately and verify byte_count, chunk_sha256, total bytes and sha256. '
            'Idle expiry 120s. Retrieval does not transcribe.' + USER_CANCEL,
            ['alias','message_id'], dict(alias=alias_field,message_id=dict(type='string',minLength=1,maxLength=MAX_MESSAGE_ID_LENGTH),
                                        transfer_key=dict(type='string',pattern='^[0-9a-f]{64}$'), cancel=dict(type='boolean',enum=[True]),
                                        parallel=dict(type='boolean'), window_id=dict(type='string',pattern='^[a-f0-9]{32}$'),
                                        file_output=dict(type='string',enum=['original']), image_output=dict(type='string',enum=['base64']), video_output=dict(type='string',enum=['original']),
                                        audio_output=dict(type='string',enum=['native','base64','video_audio']), **PAGE_FIELDS)))
        shared_tools[-1]['annotations'] = {'readOnlyHint': False}
    shared_tools.append(schema(PROFILE_PICTURE, 'Retrieve the visible WhatsApp profile picture for a resolved contact or group under current Read or Write permission. Returns image content when available.',
        ['alias'], dict(alias=alias_field, preview=dict(type='boolean'))))
    shared_tools[-1]['annotations'] = {'readOnlyHint': True}
    shared_tools.append(schema(PERMISSION_REQUEST, 'Only request approval when needed, never as a routine preflight. Request standing owner approval for one resolved chat. Existing approvals are reused.',
        ['alias','operations'], dict(alias=alias_field,operations=dict(type='array',minItems=1,maxItems=2,uniqueItems=True,
            items=dict(type='string',enum=["read","write"])))))
    if writes:
        caption_hint = ''
        if caption_prefix:
            caption_hint = (' Staged caption must start with 🤖.' if caption_prefix == '🤖' else
                            ' Verify the required account caption prefix before staging.')
        shared_tools.append(schema(CHAT_WRITE,'Call directly for the verified alias. No permission preflight. On chat_permission=allowed verify the receipt, on denied stop and follow next_step. Use one standing Write grant for this chat. Supply operation-specific fields in arguments; HA supplies the destination. Where listed, delete_message takes the exact outgoing message_id and deletes it for everyone. There is no local-only deletion mode.' + (DOCUMENT_SEND + caption_hint if 'send_media' in writes else ''),
            ['alias','operation','arguments'],dict(alias=alias_field,operation=dict(type='string',enum=sorted(writes)),
            arguments=dict(type='object', properties={'message_id':dict(type='string'), 'emoji':dict(type='string')}, additionalProperties=True))))
    if 'send_message' in allowed_tools:
        shared_tools.append(schema(TEXT_SEND, 'Send text under chat or account-wide Write without separate recipient enrollment. Preserve quote and signature rules. Verify the receipt and never retry via another tool.',
            ['alias','text'], dict(alias=alias_field,text=dict(type='string',minLength=1,maxLength=MAX_TEXT_LENGTH),
                                 reply_to=dict(type='string',minLength=1,maxLength=MAX_MESSAGE_ID_LENGTH))))

    if 'list_messages' in allowed_tools:
        entry = schema(REACTIONS,
            'Read observed emoji and counts on one visible message under standing Read or Write. '
            'Use the exact account-local chat_jid or CHAT_ alias and message_id. Empty observed_only '
            'results cannot establish historical absence. Named list_messages includes these counts in bulk.',
            ['chat_jid','message_id'], dict(chat_jid=dict(type='string'),message_id=dict(type='string',minLength=1,maxLength=MAX_MESSAGE_ID_LENGTH),
                                            limit=dict(type='integer',minimum=1,maximum=MAX_REACTION_LIMIT)))
        entry['annotations'] = {'readOnlyHint': True}
        shared_tools.append(entry)

    return shared_tools


def discover(endpoint, shared, shared_tools):
    can_rank = 'list_messages' in endpoint.allowed_tools
    tools = deepcopy(endpoint.list_tools())
    if shared and can_rank:
        from history_search import schema as history_schema
        tools = [t for t in tools if t['name'] != REACTIONS]
        tools.append(history_schema())
    for tool in tools:
        if shared and tool['name'] in ('send_media', 'drive_begin', 'drive_begin_with_progress'):
            tool['description'] = DOCUMENT_SEND.strip() + ' This tool: ' + tool.get('description', '')
        if shared and tool['name'] == 'get_media':
            tool['description'] = ('For any original file up to 2 GB use get_approved_chat_media with '
                                   'file_output=original and byte_offset=0. Inline only: ' + tool.get('description', ''))
        if tool['name'] != 'list_messages':
            continue
        tool['description'] = tool.get('description', '') + (
            ' For a CHAT_ alias use chat_jid and limit; continue a standing read with before_cursor=next_cursor.'
            f' Named text previews cap at {PREVIEW_CHARS} characters. When text_truncated=true, the cursor cannot retrieve the rest.'
            ' To match text beyond the preview use search_history with the same chat and scope only if advertised and authorized. Search results also use previews.'
            ' With standing Read or Write, a CHAT_ alias returns per-message message_id, reactions (emoji and count), reactions_truncated and reaction_coverage. Use the alias path for emoji-marked lists. Empty observed_only is incomplete historical evidence. Named reads return the alias and messages containing Unix timestamp, text, from_me relative to this target account and sender_name when available. since/until bound the observed archive; missing names must not be guessed.')
        properties = tool.get('inputSchema',{}).get('properties',{})
        if shared and can_rank:
            properties.update(deepcopy(message_options.FIELDS))
            tool['description'] += (' Use the authorized alias directly without permission preflight. Optional receipt and poll flags require direct standing access. '
                                    'Use chat_jid (alias or JID), limit 1–50 and before_cursor for these named-format pages.')
        if 'chat_jid' in properties:
            properties['before_cursor'] = dict(type='string',description='For a standing named-chat read, use the previous next_cursor to fetch older messages.')
        native = tool.get('outputSchema')
        if native:
            named = {'type': 'object', 'additionalProperties': False, 'required': ['alias','messages'],
                     'properties': {'alias': {'type':'string','pattern':'^'+ALIAS+'$'},
                                    'chat_permission':{'type':'string','enum':['allowed']},
                                    'since':{'type':'integer'},'until':{'type':'integer'},'next_cursor':{'type':['string','null']},
                                    'messages': {'type':'array','items': {
                                        'type':'object','additionalProperties':False,
                                        'required':['timestamp','text'], 'properties': {
                                            'read_receipts':{'type':'object'}, 'poll_results':{'type':'object'},
                                            'from_me':{'type':'boolean'},'sender_name':{'type':'string'},
                                            'message_id':{'type':'string'}, 'media_type':{'type':'string'}, 'reaction_coverage':{'type':'string','enum':['observed_only','unavailable']},
                                            'reactions_truncated':{'type':'boolean'},'reactions':{'type':'array','items':{
                                                'type':'object','required':['emoji','count'],'properties':{
                                                    'emoji':{'type':'string'},'count':{'type':'integer','minimum':1}}}},
                                            'text_truncated':{'type':'boolean'},
                                            'timestamp':{'type':'integer'},'text':{'type':'string','maxLength':PREVIEW_CHARS}}}}}}
            # Keep root-relative native references valid when nesting the original schema.
            root = {key:native.pop(key) for key in ('$schema','$defs','definitions') if key in native}
            tool['outputSchema'] = {**root, 'type':'object', 'anyOf':[native,named]}
    if 'list_chats' in endpoint.allowed_tools:
        tools = [tool for tool in tools if tool['name'] != 'list_chats']
        tools.append(schema('list_chats', 'List names and IDs of account-local chats within the active archive read grant. Reuse a verified row alias directly for authorized actions without a second lookup. An alias alone confers no access.',
                            [], dict(query=dict(type='string', maxLength=256),
                                     limit=dict(type='integer', minimum=1, maximum=50))))
    if can_rank:
        tools.append(dict(schema(active_chats.NAME,
            'List active authorized direct and group chats, including received-only. Unix seconds or zoned RFC3339 whole seconds [since,until), up to 31 days ending now or earlier. Direction filters chats. Both counts include automation. Archive and mute flags reflect the local worker. Participant counts are cached observations only, with Unix participant_count_observed_at. Null means unknown. Do not fan out group_info. alias_resolved indicates a saved binding. Full account Read/Write can register an exact chat on first use. Read access is checked independently. Observed archive only. Continue with next_cursor and unchanged filters.',
            ['since','until'], deepcopy(active_chats.FIELDS)), annotations={'readOnlyHint': True}))
        tools.append(schema(RANK,'Rank outgoing messages among chats in the active archive read scope. UTC Unix seconds [since,until). Counts include automated sends. Rows with limited coverage are lower bounds.',list(RANK_SCHEMA),deepcopy(RANK_SCHEMA)))
    extras = [tool for tool in TOOLS if not shared or tool['name'] != REQUEST]
    return [*tools, *deepcopy(extras + shared_tools)]
