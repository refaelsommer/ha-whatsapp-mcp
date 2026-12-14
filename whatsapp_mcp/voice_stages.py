"""One ordered Dot recognition report per fully released part. No audio or transcript storage."""
from dataclasses import dataclass, field
from time import monotonic

from invocation_timing import CHAT_LEASE_SECONDS
from whisper_client import TranscriptionError

MAX_WINDOW_PARTS = 8

# Disjoint from the deployed 0..101 one-phase journal.
PREFLIGHT = 199
START = 200
DOWNLOAD = START + 1
PREPARE = DOWNLOAD + 101
SPLIT = PREPARE + 1
RECOGNIZE = SPLIT + 101
TRANSLATE = RECOGNIZE + 101
STOP = TRANSLATE + 1
# The retained notice row also prevents an early note from being reopened
# through another mode after a service restart. Preserve the ordinary steps.
NOTE_BASE = STOP + 1
NOTE_STEPS = {'note_download': DOWNLOAD, 'note_prepare': PREPARE, 'note_ready': SPLIT}


def notice(stage, percent, part, total, *, gaps=0):
    if stage == 'preflight':
        return PREFLIGHT, 'voice.stage.preflight', None
    if stage in NOTE_STEPS:
        return NOTE_STEPS[stage], 'voice.stage.' + stage, None
    if stage in ('sending_part', 'part_ready'):
        # At most 20 parts, so adjacent completion steps are at least five apart.
        if not (type(total) is int and type(part) is int and type(gaps) is int
                and 0 <= gaps < part <= total <= 20):
            raise ValueError('Invalid voice transfer')
        prior = part - 1
        step = RECOGNIZE + 100 * prior // total + (1 if stage == 'sending_part' else 2)
        return step, 'voice.stage.' + stage, 100 * (prior - gaps) // total
    if stage in ('split','recognition'):
        if not (type(total) is int and type(part) is int and 0 <= part <= total and total > 0):
            raise ValueError('Invalid part count')
        if type(gaps) is not int or not 0 <= gaps <= part or (gaps and stage != 'recognition'):
            raise ValueError('Invalid gap count')
        # Always advance the journal on processed parts, even when coverage stays flat.
        step = 100 * part // total
        percent = 100 * (part - gaps) // total
        base = SPLIT if stage == 'split' else RECOGNIZE
        key = 'begin_recognition' if stage == 'recognition' and part == 0 else stage
        if gaps:
            key = 'partial' if part == total else 'recognition_partial'
        return base + step, 'voice.stage.' + key, percent
    if stage in ('stop_transfer', 'stop_decode', 'stop_recognition'):
        return STOP, 'voice.stage.' + stage, None
    if stage == 'download':
        if type(percent) is not int or not 0 <= percent <= 100:
            raise ValueError('Invalid voice progress')
        return DOWNLOAD + percent, 'voice.stage.download', percent
    return {'start':START, 'prepare':PREPARE, 'translate':TRANSLATE, 'stop':STOP}[stage], 'voice.stage.' + stage, None


@dataclass
class Recognition:
    """Access only under the job lock. Caller has already checked the current event and lease."""
    worker: object
    source: tuple
    total: int
    window: int = 1
    completed: int = 0
    gaps: int = 0
    terminal: bool = False
    expires: float = 0
    outstanding: dict[int, str] = field(default_factory=dict)
    partial_digest: str = ''
    final_digest: str = ''

    def __post_init__(self):
        if type(self.window) is not int or not 1 <= self.window <= MAX_WINDOW_PARTS:
            raise TranscriptionError('AUDIO_PART_UNAVAILABLE')

    @property
    def processed(self):
        return self.completed + self.gaps

    def can_release(self, part):
        """Partial pages share the next slot. Only an ordered commit frees a slot."""
        return (not self.terminal and (not self.expires or monotonic() < self.expires)
                and type(part) is int and part == self.processed + len(self.outstanding)
                and part < self.total and len(self.outstanding) < self.window)

    def released(self, part, digest, complete=True):
        if (not self.can_release(part) or not digest
                or self.partial_digest and digest != self.partial_digest):
            raise TranscriptionError('AUDIO_PART_UNAVAILABLE')
        if complete:
            self.outstanding[part] = digest
            self.partial_digest = ''
        else:
            self.partial_digest = digest
        self.expires = monotonic() + CHAT_LEASE_SECONDS

    def verify_part(self, worker, source, part, digest):
        if (worker is not self.worker or source != self.source or self.terminal
                or monotonic() >= self.expires or type(part) is not int
                or not digest or self.outstanding.get(part) != digest):
            raise TranscriptionError('AUDIO_REPORT_INVALID')

    def report(self, worker, source, part, digest, action, *, failure_stage=None):
        if (worker is not self.worker or source != self.source or self.terminal
                or monotonic() >= self.expires or type(part) is not int or not digest):
            raise TranscriptionError('AUDIO_REPORT_INVALID')
        if (action == 'translating' and self.completed and self.processed == self.total
                and part == self.total - 1 and digest == self.final_digest):
            self.terminal = True
            return 'translate', None
        if part != self.processed:
            raise TranscriptionError('AUDIO_REPORT_INVALID')
        if action == 'stopped' and self.outstanding.get(part, self.partial_digest) == digest:
            self.terminal = True
            self.outstanding.clear()
            self.partial_digest = ''
            return 'stop', None
        if self.outstanding.get(part) != digest:
            raise TranscriptionError('AUDIO_REPORT_INVALID')
        if action == 'gap' and failure_stage in ('decode', 'recognition'):
            self.gaps += 1
        elif action == 'recognized':
            self.completed += 1
        else:
            raise TranscriptionError('AUDIO_REPORT_INVALID')
        del self.outstanding[part]
        if self.processed == self.total:
            self.final_digest = digest
        self.expires = monotonic() + CHAT_LEASE_SECONDS
        return 'recognition', 100 * self.completed // self.total
