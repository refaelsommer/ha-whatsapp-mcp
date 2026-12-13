"""Progress notices using the account's existing scoped WhatsApp endpoint."""
from contextlib import closing
from copy import deepcopy
from datetime import datetime
import hashlib
import hmac
import time
import re
import sqlite3

from cloud_catalog import AccountEndpoint
from drive_jobs import valid_job
from transfer_notice import TransferNotices, EditWindowClosed

BEGIN = 'drive_begin_with_progress'
SYNC = 'drive_sync_progress'


class ScopedNoticeProvider:
    def __init__(self, db_path, endpoint, signing_key=None):
        self.signing_key = signing_key
        self.database, self.endpoint = db_path, endpoint
        with closing(sqlite3.connect(db_path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS notice_targets '
                       '(job TEXT PRIMARY KEY, recipient TEXT NOT NULL, reply_to TEXT NOT NULL)')

    def target(self, job):
        with closing(sqlite3.connect(self.database)) as db:
            row = db.execute('SELECT recipient,reply_to FROM notice_targets WHERE job=?',(job,)).fetchone()
        if not row:
            raise ValueError('Unknown progress job')
        return row

    def send(self, job, text):
        jid, quote = self.target(job)
        response = self.endpoint.call_tool('send_message',dict(recipient=jid,reply_to=quote,text=text))
        message = response.get('structuredContent') or {}
        if response.get('isError') or message.get('chat_jid') != jid or message.get('from_me') is not True:
            raise RuntimeError('Progress message receipt unconfirmed')
        return message.get('id')

    def edit(self, job, receipt, text):
        jid, quote = self.target(job)
        edit_notice(self.endpoint, self.signing_key, job, jid, quote, receipt, text)


def edit_notice(endpoint, signing_key, job, jid, quote, receipt, text):
    """Edit only an existing quoted progress receipt on the same account."""
    args = dict(chat_jid=jid,message_id=receipt,text=text)
    tool = 'edit_message'
    if signing_key:
        tool = 'edit_transfer_notice'
        expires = int(time.time()) + 25
        fields = ['notice-edit-v1', endpoint.ref, job, jid, receipt, quote, text, str(expires)]
        proof = hmac.new(bytes.fromhex(signing_key), chr(0).join(fields).encode(), hashlib.sha256).hexdigest()
        args.update(job=job,reply_to=quote,expires=expires,proof=proof)
    response = endpoint.call_tool(tool,args)
    message = response.get('structuredContent') or {}
    if response.get('isError') and message.get('error_code') == 'EDIT_WINDOW_CLOSED':
        raise EditWindowClosed()
    if (response.get('isError') or message.get('chat_jid') != jid or message.get('id') != receipt
            or message.get('from_me') is not True):
        raise RuntimeError('Progress edit unconfirmed')


def notice_database(accounts, ref, generation):
    return accounts.root / ref / ('notices-'+hashlib.sha256(generation.encode()).hexdigest()+'.sqlite')


def poll_notices(accounts, endpoint, stop):
    # Only an explicitly configured progress route can run this loop.
    while not stop.wait(10):
        try:
            generation = accounts.generation(endpoint.ref)
            if not generation or endpoint.ref in accounts.deleting():
                continue
            path = notice_database(accounts, endpoint.ref, generation)
            if not path.exists():
                continue
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
                jobs = db.execute("SELECT job FROM transfer_notices WHERE state IN ('ready','window_closed') "
                                  "AND step < 84 AND enabled_at > unixepoch()-86400").fetchall()
            for (job,) in jobs:
                if stop.is_set() or generation != accounts.generation(endpoint.ref):
                    break
                try:
                    endpoint.call_tool(SYNC, {'job':job})
                except (ValueError, OSError, RuntimeError, sqlite3.Error):
                    continue
        except (ValueError, OSError, RuntimeError, sqlite3.Error):
            continue


def active_fixture(fixture):
    start, end = (datetime.fromisoformat(fixture[k].replace('Z','+00:00')).timestamp()
                  for k in ('starts_at','expires_at'))
    return start <= time.time() < end


def fixture_owns_job(path, fixture, job):
    if not active_fixture(fixture) or not isinstance(job, str):
        return False
    with closing(sqlite3.connect(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='notice_fixture_jobs'").fetchone():
            return False
        return db.execute('SELECT 1 FROM notice_fixture_jobs WHERE request_key=? AND job=?',
                          (fixture['request_key'], job)).fetchone() is not None


def bind(endpoint, accounts, signing_key=None, fixture=None):
    required = {'drive_begin','drive_commit','drive_status','drive_report_upload','send_message','edit_message'}
    if signing_key:
        required.remove('edit_message')
    if not required <= endpoint.allowed_tools:
        raise ValueError('Existing scoped send, edit and Drive operations required')

    def discover():
        tools = endpoint.list_tools()
        available = {t['name'] for t in tools}
        if not required <= available or (signing_key and 'edit_transfer_notice' not in available):
            return tools
        tool = deepcopy(next(t for t in tools if t['name']=='drive_begin'))
        tool.update(name=BEGIN,description='Begin a Drive transfer and request quoted progress notices in its destination.')
        schema = tool['inputSchema']
        schema['properties'].update(progress_language={'type':'string','enum':['en','he']},
                                    reply_to={'type':'string','minLength':1,'maxLength':128})
        schema['required'].extend(['progress_language','reply_to'])
        sync = deepcopy(next(t for t in tools if t['name']=='drive_status'))
        sync.update(name=SYNC,description='Update this opted-in transfer notice from current account-local progress and delivery status.')
        sync.pop('annotations',None)
        return [*tools,tool,sync]

    def call(name,args):
        if name not in (BEGIN,SYNC,'drive_report_upload','drive_commit'):
            return endpoint.call_tool(name,args)
        generation = accounts.generation(endpoint.ref)
        if not generation or endpoint.ref in accounts.deleting():
            raise ValueError('Account unavailable')
        accounts.directory(endpoint.ref)
        path = notice_database(accounts, endpoint.ref, generation)
        provider = ScopedNoticeProvider(path,endpoint,signing_key)
        notices = TransferNotices(path,provider)
        if fixture and name in (SYNC, 'drive_report_upload') and not fixture_owns_job(path, fixture, args.get('job')):
            raise ValueError('Outside approved progress test')
        if name==BEGIN:
            native = dict(args)
            language = native.pop('progress_language',None)
            quote = native.pop('reply_to',None)
            if language not in ('en','he') or not isinstance(quote,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',quote):
                raise ValueError('Invalid notice options')
            if fixture:
                if (not active_fixture(fixture) or quote != fixture['reply_to']
                        or native.get('recipient') != fixture['chat_jid']
                        or native.get('request_key') != fixture['request_key']):
                    raise ValueError('Outside approved progress test')
            response = endpoint.call_tool('drive_begin',native)
            status = response.get('structuredContent') or {}
            job = status.get('job')
            if response.get('isError') or not valid_job(job):
                return response
            with closing(sqlite3.connect(path)) as db, db:
                db.execute('INSERT OR IGNORE INTO notice_targets VALUES (?,?,?)',(job,native['recipient'],quote))
            if provider.target(job)!=(native['recipient'],quote):
                raise ValueError('Progress binding conflict')
            if fixture:
                with closing(sqlite3.connect(path)) as db, db:
                    db.execute('CREATE TABLE IF NOT EXISTS notice_fixture_jobs (request_key TEXT PRIMARY KEY,job TEXT UNIQUE)')
                    db.execute('INSERT OR IGNORE INTO notice_fixture_jobs VALUES(?,?)',(fixture['request_key'],job))
            notices.enable(job,language)
            status = dict(job=job,upload_percent=0)
        else:
            response = endpoint.call_tool('drive_status' if name==SYNC else name,args)
            status = response.get('structuredContent') or {}
            job = args.get('job')
        if fixture and not fixture_owns_job(path, fixture, job):
            return response
        if not response.get('isError') and job and accounts.generation(endpoint.ref)==generation:
            try:
                notices.update(job,status)
            except (RuntimeError, OSError, ValueError, sqlite3.Error):
                # Return the media operation's original result, especially its upload URL.
                # The durable reservation prevents resending an uncertain notice.
                pass
        return response
    return AccountEndpoint(endpoint.ref,endpoint.allowed_tools,discover,call)
