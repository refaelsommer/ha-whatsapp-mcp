class Note:
    """One original Opus recording or one complete extracted video soundtrack."""
    def __init__(self):
        self.data = bytearray()
        self.digest = self.size = self.duration = self.kind = None

    def add(self, page):
        check(set(page) == {'source_kind', 'bytes', 'sha256', 'duration_ms', 'byte_offset',
                            'audio_base64', 'chunk_sha256'}, 'page_shape')
        offset = len(self.data)
        same(page, byte_offset=offset)
        size, duration, digest = page['bytes'], page['duration_ms'], page['sha256']
        kind = page['source_kind']
        check(type(size) is int and 0 < size <= MAX_BYTES, 'size')
        check(kind in ('audio', 'video') and type(duration) is int
              and (duration > 0 or kind == 'audio' and duration == 0)
              and duration <= 2700000, 'duration')
        check(type(digest) is str and re.fullmatch('[a-f0-9]{64}', digest), 'digest')
        if not offset:
            self.size, self.duration, self.digest, self.kind = size, duration, digest, kind
        same(page, bytes=self.size, duration_ms=self.duration, sha256=self.digest, source_kind=self.kind)
        count = min(PAGE, size - offset)
        encoded = page['audio_base64']
        check(count > 0 and type(encoded) is str, 'page')
        try:
            block = base64.b64decode(encoded, validate=True)
        except ValueError:
            raise Refused('encoding') from None
        check(len(block) == count and base64.b64encode(block).decode() == encoded, 'byte_count')
        same(page, chunk_sha256=sha256(block).hexdigest())
        self.data.extend(block)
        if len(self.data) == size:
            check(sha256(self.data).hexdigest() == digest, 'whole_digest')
            return True
        return False


def permission(message, digest, stage):
    check(set(message) == {'allow', 'sha256'}, 'permission')
    same(message, allow=stage, sha256=digest)
