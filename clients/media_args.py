"""Local file adapter for the private Dot clients. Contains no account secrets."""
import base64
import mimetypes
from pathlib import Path

MAX_INLINE_BYTES = 16 * 1024 * 1024


def prepare_media(arguments, local_file=None):
    if not isinstance(arguments, dict):
        raise ValueError('arguments must be a JSON object')
    args = dict(arguments)
    if not isinstance(args.get('recipient'), str) or not args['recipient'].strip():
        raise ValueError('send_media requires an explicit approved recipient')
    if args.get('kind') not in ('document', 'image', 'video', 'audio'):
        raise ValueError('kind must be document, image, video or audio')
    if local_file:
        if any(args.get(key) for key in ('data', 'path', 'source_url')):
            raise ValueError('--file cannot be combined with data, path or source_url')
        path = Path(local_file).expanduser()
        with path.open('rb') as source:
            data = source.read(MAX_INLINE_BYTES + 1)
        if not data:
            raise ValueError('file is empty')
        if len(data) > MAX_INLINE_BYTES:
            raise ValueError('inline adapter limit 16 MiB. For MP4 through 800 MiB use staged write_approved_chat send_media kind=document (video_document_client). For other large files use an approved document route')
        args['data'] = base64.b64encode(data).decode('ascii')
        args.setdefault('file_name', path.name)
        mime = mimetypes.guess_type(path.name)[0]
        if mime:
            args.setdefault('mime_type', mime)
    if sum(bool(args.get(key)) for key in ('data', 'path', 'source_url')) != 1:
        raise ValueError('provide exactly one file source: --file, data, path or source_url')
    if args.get('source_url') and args['kind'] == 'document' and not args.get('file_name'):
        raise ValueError('source_url documents require file_name')
    return args


def dry_run_summary(args):
    """Never echo base64, source URLs, captions, or recipient identifiers."""
    return {'dry_run': True, 'sent': False, 'tool': 'send_media',
            'kind': args['kind'], 'source': next(k for k in ('data', 'path', 'source_url') if args.get(k))}
