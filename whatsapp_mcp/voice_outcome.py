"""Preserve known invocation outcomes across hosts that flatten MCP tool errors."""

DIRECT = frozenset(prefix + '__get_invocation_audio' for prefix in ('person_a','person_b','paired_phone'))


def allowed(name, dot):
    if not isinstance(name, str):
        return False
    if dot:
        return not name.endswith(('__transcribe_message', '__transcribe_invocation_audio'))
    return not name.endswith('__get_invocation_audio')


INVOCATION_TOOLS = DIRECT | frozenset({'paired_phone__transcribe_message',
                              'person_a__transcribe_invocation_audio',
                              'person_b__transcribe_invocation_audio'})
_STAGES = {
    'authorization': 'READ_NOT_GRANTED AUDIO_SOURCE_UNAVAILABLE ACCOUNT_UNAVAILABLE',
    'download': ('ATTACHMENT_UNAVAILABLE AUDIO_BUSY AUDIO_DOWNLOAD_FAILED AUDIO_DOWNLOAD_TIMEOUT '
                 'AUDIO_SOURCE_UNAVAILABLE_AT_WORKER AUDIO_INCOMPLETE AUDIO_INVALID_LENGTH AUDIO_TOO_LARGE'),
    'format': 'AUDIO_FORMAT_UNSUPPORTED UNSUPPORTED_AUDIO_FORMAT AUDIO_CONTAINER_UNSUPPORTED AUDIO_PROBE_FAILED AUDIO_SINGLE_STREAM_REQUIRED AUDIO_CODEC_UNSUPPORTED',
    'storage': 'AUDIO_STORAGE_FULL',
    'decode': 'AUDIO_DECODE_FAILED AUDIO_DECODE_TIMEOUT AUDIO_DURATION_UNSUPPORTED',
    'recognition': ('WHISPER_TIMEOUT WHISPER_FAILED WHISPER_UNAVAILABLE WHISPER_RESPONSE_UNAVAILABLE '
                    'NO_SPEECH_RECOGNIZED'),
    'encode': 'AUDIO_ENCODE_FAILED AUDIO_ENCODE_TIMEOUT',
    'paging': 'AUDIO_REPORT_INVALID AUDIO_PART_UNAVAILABLE TRANSCRIPT_PAGE_EXPIRED TRANSCRIPT_OFFSET_INVALID',
    'capacity': 'TRANSCRIPTION_BUSY',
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


def report_kind(arguments, result):
    """Return only a fixed diagnostic label for a matched progress receipt."""
    action = arguments.get('progress_action')
    stage = result.get('stage')
    if (type(arguments.get('part')) is not int or type(result.get('part')) is not int
            or arguments['part'] != result['part'] or not arguments.get('part_sha256')
            or result.get('part_sha256') != arguments['part_sha256']):
        return 'unclassified'
    if stage == 'recognition' and action in ('recognized', 'gap'):
        return action
    if stage == 'translate' and action == 'translating':
        return 'translating'
    if stage in ('stop', 'stop_transfer', 'stop_decode', 'stop_recognition') and action == 'stopped':
        return 'stopped'
    return 'unclassified'
