"""Durable single-message progress for an opted-in account-local transfer."""
from contextlib import closing
import re
import sqlite3


class EditWindowClosed(Exception):
    """The provider definitively rejected the edit because the window closed."""


TEXT = {
    'en': ('Uploading to Drive', 'Downloading to Home Assistant', 'Sending to WhatsApp…',
           'WhatsApp delivery is unconfirmed', 'Transfer stopped before delivery', '✅ Delivered to WhatsApp'),
    'he': ('מעלה ל-Drive', 'מוריד ל-Home Assistant', 'שולח ל-WhatsApp…',
           'טרם התקבל אישור מסירה מ-WhatsApp', 'ההעברה נעצרה לפני המסירה', '✅ נמסר ל-WhatsApp'),
}


class TransferNotices:
    """Provider operations resolve the recipient from the authenticated media job."""
    def __init__(self, database, provider):
        self.database = database
        self.provider = provider
        with closing(sqlite3.connect(database)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS transfer_notices (job TEXT PRIMARY KEY, '
                       'language TEXT NOT NULL, receipt TEXT, step INTEGER NOT NULL DEFAULT -1, '
                       "state TEXT NOT NULL DEFAULT 'ready')")

            db.execute('BEGIN IMMEDIATE')
            if 'enabled_at' not in {row[1] for row in db.execute('PRAGMA table_info(transfer_notices)')}:
                db.execute('ALTER TABLE transfer_notices ADD COLUMN enabled_at INTEGER NOT NULL DEFAULT 0')

    def enable(self, job, language):
        if language not in TEXT:
            raise ValueError('Unsupported progress language')
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('INSERT OR IGNORE INTO transfer_notices(job,language,enabled_at) VALUES(?,?,unixepoch())',(job,language))
            if db.execute('SELECT language FROM transfer_notices WHERE job=?',(job,)).fetchone() != (language,):
                raise ValueError('Progress language already selected')

    def update(self, job, status):
        if status.get('job') != job:
            raise ValueError('Progress status belongs to another job')
        delivered = status.get('media_state')=='succeeded' and bool(
            re.fullmatch(r'[a-zA-Z0-9_-]{1,128}', status.get('receipt') or ''))
        media_state = status.get('media_state')
        if delivered:
            phase = 5
        elif media_state in ('cancelled','expired','interrupted'):
            phase = 4
        elif media_state == 'unknown_outcome':
            phase = 3
        elif status.get('ha_fetch_percent') == 100:
            phase = 2
        else:
            phase = 1 if 'ha_fetch_percent' in status else 0
        terminal = phase in (4,5)
        bucket = 0
        if phase < 2:
            percent = status.get(('upload_percent','ha_fetch_percent')[phase])
            if type(percent) is not int or not 0 <= percent <= 100:
                return
            bucket = percent // 5
        step = phase*21 + bucket
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT language,receipt,step,state FROM transfer_notices WHERE job=?',(job,)).fetchone()
            if not row:
                return
            language, receipt, previous, state = row
            if previous >= step or state not in ('ready','window_closed') or (state=='window_closed' and not terminal):
                return
            # Persist intent before the WhatsApp call. A crash or timeout leaves the
            # row reserved; a second process cannot send a duplicate on restart.
            db.execute("UPDATE transfer_notices SET state='reserved' WHERE job=?",(job,))
        text = '🤖 ' + TEXT[language][phase]
        if (media_state == 'interrupted' and status.get('upload_percent') == 100
                and status.get('drive_state') == 'review_required' and not status.get('receipt')):
            text = {'en': '🤖 Uploaded to Drive. WhatsApp delivery is unconfirmed.',
                    'he': '🤖 הקובץ הועלה ל-Drive. טרם התקבל אישור מסירה מ-WhatsApp.'}[language]
        if phase < 2:
            text += '… ' + str(bucket*5) + '%'
        try:
            if receipt and state!='window_closed':
                self.provider.edit(job, receipt, text)
            else:
                receipt = self.provider.send(job, text)
                if not isinstance(receipt,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,128}',receipt):
                    raise ValueError('Missing progress receipt')
        except EditWindowClosed:
            if not receipt or state=='window_closed':
                raise
            with closing(sqlite3.connect(self.database)) as db, db:
                db.execute("UPDATE transfer_notices SET state='window_closed' WHERE job=?",(job,))
            if terminal:
                self.update(job,status)
            return
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE transfer_notices SET state='ready',receipt=?,step=? WHERE job=?",(receipt,step,job))
