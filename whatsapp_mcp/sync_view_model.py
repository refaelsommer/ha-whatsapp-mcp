"""Presentation state for a single dashboard and polling snapshot."""
from dataclasses import dataclass
from hashlib import sha256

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

    def dashboard_stamp(self,form_token):
        # Invalidate old form tokens and refresh availability after an HA restart.
        instance = sha256(form_token.encode()).hexdigest()[:16]
        return instance + '-' + self.stamp

    def unavailable_reason(self,mode,external):
        if self.locked:
            return 'dashboard.wait_for_the_current_operation_to_finish'
        if mode=='dot':
            return 'dashboard.dot_saves_directly_to_home_assistant'
        if not external:
            return 'dashboard.backup.connect_service'
        return 'dashboard.backup.verify_webhook'

    @property
    def stamp(self):
        return '.'.join(str(self.state.get(k,'')) for k in ('sid','phase','updated','progress','bytes'))

    def schedule_status(self,hours,external,mode,slot):
        if not hours:
            return 'dashboard.off'
        if not external:
            return 'dashboard.setup_required'
        if mode!='grok':
            return 'dashboard.paused_while_dot_is_active'
        if not slot:
            return 'dashboard.waiting_for_first_backup'
        return 'dashboard.scheduled'

    def selection(self, selected, mode):
        return self.state['target'] if self.locked else selected or mode

    def progress(self):
        maximum = self.state['bytes']
        checking = maximum and self.state['progress']==maximum
        if self.phase=='verify':
            return 3,'dashboard.checking_responder_access',0
        if self.phase=='restore':
            return 2,'dashboard.checking_restored_database' if checking else 'dashboard.restoring_and_verifying',maximum
        return 1,'dashboard.verifying_backup' if checking else 'dashboard.creating_backup',maximum
