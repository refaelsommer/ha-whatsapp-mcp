"""Drive staging for one account-local media controller."""
import json
import os
import sqlite3
import threading
import time

from drive_delivery import stage_and_commit, finish_cleanup
from drive_staging import DriveReauthorizationRequired, StagedFile, access_token, begin_upload


RECONCILE_POLL_SECONDS = 5
REVIEW_RECHECK_SECONDS = 300
SHUTDOWN_TIMEOUT_SECONDS = 2


class DriveJobs:
    def __init__(self, root, controller):
        self.controller = controller
        config = json.loads((root / 'drive.json').read_text())
        self.folder = config['folder_id']
        self.token = lambda: access_token(config)
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.fetchers = set()
        self.db = sqlite3.connect(root / 'drive-jobs.sqlite', check_same_thread=False)
        os.chmod(root / 'drive-jobs.sqlite', 0o600)
        self.db.execute('CREATE TABLE IF NOT EXISTS jobs (job TEXT PRIMARY KEY, args TEXT, file_id TEXT, session TEXT, state TEXT)')
        self.db.execute('CREATE TABLE IF NOT EXISTS fetch_progress (job TEXT PRIMARY KEY, received INTEGER NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS fetch_sample (job TEXT PRIMARY KEY, received INTEGER NOT NULL, observed INTEGER NOT NULL)')
        # An interrupted fetch can never be assumed delivered.
        with self.db:
            self.db.execute("UPDATE jobs SET state='reconcile' WHERE state='fetching'")
        self.reaper = threading.Thread(target=self._reconcile, daemon=True)
        self.reaper.start()

    def begin(self, args):
        with self.lock, self.db:
            media = self.controller.begin(args)
            job = media['job']
            row = self.db.execute('SELECT session,state FROM jobs WHERE job=?',(job,)).fetchone()
            if media['state'] != 'receiving':
                if row and row[1] == 'awaiting_upload':
                    self._state(job, 'reconcile')
                    return dict(job=job, state='reconcile', media_state=media['state'])
                return dict(job=job, state=row[1] if row else media['state'], media_state=media['state'])
            if row:
                return dict(job=job, state=row[1], **({'upload_url':row[0]} if row[0] and row[1]=='awaiting_upload' else {}))
            try:
                _, fid, session = begin_upload(self.folder,args['size'],args['sha256'],self.token)
            except DriveReauthorizationRequired:
                # Token exchange precedes even ID allocation. No Drive session or commit exists.
                if self.controller.cancel(job)['state'] != 'cancelled':
                    raise
                return dict(error_code='DRIVE_REAUTH_REQUIRED', automatic_retry=False,
                            reason='Drive staging authorization expired or revoked. No upload created. Reauthorize Drive separately. For files already available locally use staged write_approved_chat send_media through 800 MiB.')
            self.db.execute('INSERT INTO jobs VALUES(?,?,?,?,?)',
                            (job,json.dumps(args),fid,session,'awaiting_upload'))
            return dict(job=job,state='awaiting_upload',upload_url=session)

    def _record(self, job):
        row = self.db.execute('SELECT args,file_id,state FROM jobs WHERE job=?',(job,)).fetchone()
        if not row:
            raise ValueError('Unknown Drive job')
        args = json.loads(row[0])
        return args, StagedFile(row[1],self.folder,args['size'],args['sha256'],self.token), row[2]

    def _state(self, job, state):
        with self.lock, self.db:
            self.db.execute('UPDATE jobs SET state=?,session=NULL WHERE job=?',(state,job))

    def cancel(self, job):
        with self.lock:
            _, source, state = self._record(job)
            if state == 'cancelled_deleted':
                return self.status(job)
            if state not in ('awaiting_upload', 'cancel_cleanup'):
                raise ValueError('Drive job already committed or under review')
            media = self.controller.status(job)
            if media.get('receipt') or media['state'] not in ('receiving','cancelled','expired','interrupted'):
                raise ValueError('Media dispatch cannot be excluded')
            # Fence every future commit before releasing capacity or deleting bytes.
            with self.db:
                self.db.execute("UPDATE jobs SET state='cancel_cleanup' WHERE job=?", (job,))
            if media['state'] == 'receiving':
                media = self.controller.cancel(job)
                if media['state'] != 'cancelled':
                    raise ValueError('Cancellation unconfirmed')
            session, = self.db.execute('SELECT session FROM jobs WHERE job=?',(job,)).fetchone()
            if session:
                source.close_upload(session)
                self._state(job, 'cancel_cleanup')
            source.discard_upload()
            self._state(job,'cancelled_deleted')
            return self.status(job)

    def commit(self, job):
        with self.lock:
            args,source,state = self._record(job)
            if state == 'awaiting_upload':
                media_state = self.controller.status(job)['state']
                if media_state != 'receiving':
                    # The ledger may have recovered or expired while the client was
                    # uploading to Google. Only the existing receipt path may clean up.
                    self._state(job, 'reconcile')
                    return self.status(job)
                if self.stop.is_set():
                    raise ValueError('Drive coordinator stopping')
                source.validate()
                committed = False

                def fetch_after_commit():
                    # Wait until this commit releases the lock, including on a DB failure.
                    try:
                        with self.lock:
                            if not committed:
                                return
                        self._fetch(job, args, source)
                    finally:
                        with self.lock:
                            self.fetchers.discard(threading.current_thread())

                thread = threading.Thread(target=fetch_after_commit, daemon=True)
                thread.start()
                self.fetchers.add(thread)
                self._state(job, 'fetching')
                committed = True
        return self.status(job)

    def _fetch(self, job, args, source):
        try:
            def record_fetch(received):
                with self.lock, self.db:
                    self.db.execute('INSERT OR REPLACE INTO fetch_progress VALUES (?,?)', (job,received))
                    if 0 < received * 100 // args['size'] < 100:
                        self.db.execute('INSERT OR IGNORE INTO fetch_sample VALUES (?,?,unixepoch())',(job,received))
            stage_and_commit(source,self.controller,args,on_fetch=record_fetch)
        except Exception:
            # Check the ledger before deciding whether cancellation is safe.
            if self.controller.status(job)['state'] == 'receiving':
                self.controller.cancel(job)
        finally:
            self._state(job,'reconcile')

    def status(self, job):
        with self.lock:
            args,_,state = self._record(job)
            row = self.db.execute('SELECT received FROM fetch_progress WHERE job=?',(job,)).fetchone()
            sample = self.db.execute('SELECT received,observed FROM fetch_sample WHERE job=?',(job,)).fetchone()
        media = self.controller.status(job)
        result = dict(job=job,declared_bytes=args['size'],drive_state=state,media_state=media['state'],receipt=media.get('receipt'))
        if row:
            result.update(ha_fetch_bytes=row[0], ha_fetch_percent=row[0]*100//args['size'])
        if sample:
            result['ha_fetch_sample'] = dict(received_bytes=sample[0],percent=sample[0]*100//args['size'],observed_unix=sample[1])
        return result

    def _reconcile(self):
        next_review = 0
        while not self.stop.wait(RECONCILE_POLL_SECONDS):
            now = time.monotonic()
            include_reviews = now >= next_review
            if include_reviews:
                next_review = now + REVIEW_RECHECK_SECONDS
            self._reconcile_once(include_reviews)

    def _reconcile_once(self, include_reviews):
        with self.lock:
            jobs = list(self.db.execute("SELECT job,state FROM jobs WHERE state IN ('reconcile','verifying_deletion') "
                                        "OR (? AND state='review_required')", (include_reviews,)))
        for job, previous_state in jobs:
            try:
                with self.lock:
                    _, source, _ = self._record(job)
                media = self.controller.status(job)
                if media['state']=='succeeded':
                    result = finish_cleanup(source, self.controller, job,
                                            delete_accepted=previous_state == 'verifying_deletion',
                                            record_acceptance=lambda: self._state(job, 'verifying_deletion'))
                    if result['drive_cleanup'] == 'deleted':
                        self._state(job,'deleted')
                elif previous_state != 'review_required' and media['state'] in ('expired','interrupted','unknown_outcome','cancelled'):
                    self._state(job,'review_required')
            except Exception:
                continue

    def close(self, timeout=SHUTDOWN_TIMEOUT_SECONDS):
        deadline = time.monotonic() + timeout
        with self.lock:
            self.stop.set()
            threads = [self.reaper, *self.fetchers]
        for thread in threads:
            thread.join(max(0, deadline - time.monotonic()))
        if any(thread.is_alive() for thread in threads):
            return False
        with self.lock:
            self.db.close()
        return True
