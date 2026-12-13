"""One ordered Dot recognition report per fully released part. No audio or transcript storage."""
from dataclasses import dataclass
from time import monotonic

from invocation_timing import CHAT_LEASE_SECONDS
from whisper_client import TranscriptionError

# Disjoint from the deployed 0..101 one-phase journal.
START = 200
DOWNLOAD = START + 1
PREPARE = DOWNLOAD + 101
SPLIT = PREPARE + 1
RECOGNIZE = SPLIT + 101
TRANSLATE = RECOGNIZE + 101
STOP = TRANSLATE + 1


def notice(stage, percent, part, total):
    if stage in ('split','recognition'):
        if not (type(total) is int and type(part) is int and 0 <= part <= total and total > 0):
            raise ValueError('Invalid part count')
        percent = 100 * part // total
        base = SPLIT if stage == 'split' else RECOGNIZE
        key = 'begin_recognition' if stage == 'recognition' and part == 0 else stage
        return base + percent, 'voice.stage.' + key, percent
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
    completed: int = 0
    digest: str = ''
    waiting: bool = False
    terminal: bool = False
    expires: float = 0

    def released(self, part, digest, complete=True):
        if self.waiting or self.terminal or part != self.completed or part >= self.total:
            raise TranscriptionError('AUDIO_PART_UNAVAILABLE')
        self.digest = digest
        self.waiting = complete
        self.expires = monotonic() + CHAT_LEASE_SECONDS

    def report(self, worker, source, part, digest, action):
        if (worker is not self.worker or source != self.source or self.terminal or
                monotonic() >= self.expires or not digest or digest != self.digest):
            raise TranscriptionError('AUDIO_REPORT_INVALID')
        if action == 'translating' and self.completed == self.total and part == self.total - 1:
            self.terminal = True
            return 'translate', None
        if part != self.completed or (not self.waiting and action != 'stopped'):
            raise TranscriptionError('AUDIO_REPORT_INVALID')
        if action == 'stopped':
            self.terminal = True
            return 'stop', None
        if action != 'recognized':
            raise TranscriptionError('AUDIO_REPORT_INVALID')
        self.waiting = False
        self.completed += 1
        if self.completed < self.total:
            self.digest = ''
        self.expires = monotonic() + CHAT_LEASE_SECONDS
        return 'recognition', 100 * self.completed // self.total
