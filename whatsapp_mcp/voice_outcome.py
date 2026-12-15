"""Preserve known invocation outcomes across hosts that flatten MCP tool errors."""

DIRECT = frozenset(prefix + '__get_invocation_audio' for prefix in ('person_a','person_b','paired_phone'))


def allowed(name, dot):
    if not isinstance(name, str):
        return False
    if dot:
        return not name.endswith(('__transcribe_message', '__transcribe_invocation_audio'))
    return name not in HA_INVOCATION


HA_INVOCATION = frozenset({'paired_phone__transcribe_message',
                              'person_a__transcribe_invocation_audio',
                              'person_b__transcribe_invocation_audio'})
INVOCATION_TOOLS = DIRECT | HA_INVOCATION
_STAGES = {
    'authorization': 'READ_NOT_GRANTED AUDIO_SOURCE_UNAVAILABLE ACCOUNT_UNAVAILABLE',
    'download': ('ATTACHMENT_UNAVAILABLE AUDIO_BUSY AUDIO_DOWNLOAD_FAILED AUDIO_DOWNLOAD_TIMEOUT '
                 'AUDIO_SOURCE_UNAVAILABLE_AT_WORKER AUDIO_INCOMPLETE AUDIO_INVALID_LENGTH AUDIO_TOO_LARGE '
                 'VIDEO_BUSY VIDEO_DOWNLOAD_FAILED VIDEO_DOWNLOAD_TIMEOUT VIDEO_SOURCE_UNAVAILABLE '
                 'VIDEO_INCOMPLETE VIDEO_INVALID_LENGTH VIDEO_TOO_LARGE'),
    'format': 'NO_AUDIO_STREAM VIDEO_FORMAT_UNSUPPORTED AUDIO_FORMAT_UNSUPPORTED UNSUPPORTED_AUDIO_FORMAT AUDIO_CONTAINER_UNSUPPORTED AUDIO_PROBE_FAILED AUDIO_SINGLE_STREAM_REQUIRED AUDIO_CODEC_UNSUPPORTED',
    'storage': 'VIDEO_STORAGE_FULL AUDIO_STORAGE_FULL',
    'decode': 'VIDEO_AUDIO_FAILED AUDIO_DECODE_FAILED AUDIO_DECODE_TIMEOUT AUDIO_DURATION_UNSUPPORTED',
    'recognition': ('WHISPER_TIMEOUT WHISPER_FAILED WHISPER_UNAVAILABLE WHISPER_RESPONSE_UNAVAILABLE '
                    'NO_SPEECH_RECOGNIZED'),
    'encode': 'AUDIO_ENCODE_FAILED AUDIO_ENCODE_TIMEOUT',
    'paging': 'AUDIO_REPORT_INVALID AUDIO_PART_UNAVAILABLE TRANSCRIPT_PAGE_EXPIRED TRANSCRIPT_OFFSET_INVALID',
    'capacity': 'TRANSCRIPTION_BUSY AUDIO_RUN_ACTIVE',
    'processing': 'TRANSCRIPTION_PREPARING TRANSCRIPTION_FAILED',
}
STAGE = {code:stage for stage,codes in _STAGES.items() for code in codes.split()}


def outcome(value):
    """Never log arbitrary worker strings or propagate unverified diagnostic fields."""
    code = value.get('error_code')
    if not isinstance(code,str) or code not in STAGE:
        code = 'TRANSCRIPTION_FAILED'
    if code == 'TRANSCRIPTION_PREPARING' and value.get('state') == 'processing':
        return dict(value)
    if code == 'TRANSCRIPTION_PREPARING':
        code = 'TRANSCRIPTION_FAILED'
    result = dict(state='failed',error_code=code,failed_stage=STAGE[code])
    for field in ('limit_bytes','limit_seconds'):
        if type(value.get(field)) is int and value[field] > 0:
            result[field] = value[field]
    return result
