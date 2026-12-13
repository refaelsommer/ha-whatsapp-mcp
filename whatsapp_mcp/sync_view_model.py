"""Presentation state for a single dashboard and polling snapshot."""
from dataclasses import dataclass

import context_repository as repository

LABELS = {'dot':'Dot', 'grok':'GrokBot'}
KIB = 1024
MIB = KIB * KIB


def size_label(size):
    return f'{size / MIB:.1f} MiB' if size>=MIB else f'{size / KIB:.1f} KiB'


@dataclass(frozen=True)
class SyncViewModel:
    state: dict

    @property
    def phase(self):
        return self.state.get('phase','')

    @property
    def transferring(self):
        return self.phase in repository.ACTIVE

    @property
    def locked(self):
        return repository.is_locked(self.phase)

    @property
    def stamp(self):
        return '.'.join(str(self.state.get(k,'')) for k in ('sid','phase','updated','progress','bytes'))

    def schedule_status(self,hours,external,mode,slot):
        if not hours:
            return 'Off'
        if not external:
            return 'Setup required'
        if mode!='grok':
            return 'Paused while Dot is active'
        if not slot:
            return 'Waiting for first backup'
        return 'Scheduled'

    def selection(self, selected, mode):
        return self.state['target'] if self.locked else selected or mode

    def progress(self):
        maximum = self.state['bytes']
        checking = maximum and self.state['progress']==maximum
        if self.phase=='verify':
            return 3,'Checking responder access',0
        if self.phase=='restore':
            return 2,'Checking restored database' if checking else 'Restoring and verifying',maximum
        return 1,'Verifying backup' if checking else 'Creating backup',maximum
