"""Bounded in-memory integrity check for an explicitly sidecar-free SQLite image.

No source file, checkpoint, restore or connection to a live database. Execute in
an owned resource-limited worker. Structural integrity is not schema compatibility.
"""
import sqlite3
from cloud_whatsapp_schema import TABLE_COLUMNS

MAX_SQLITE_BYTES=128*1024*1024


def verify_sqlite_image(data,check,*,kind=None,account=None,device_jid=None):
    database=None
    try:
        if (type(data) not in (bytes,bytearray) or not 100<=len(data)<=MAX_SQLITE_BYTES
                or data[:16]!=b'SQLite format 3\0' or data[18] not in (1,2) or data[19] not in (1,2)
                or not callable(check) or not hasattr(sqlite3.Connection,'deserialize')):raise ValueError()
        if device_jid is not None and (kind!='whatsapp' or type(device_jid) is not str
                or not 1<=len(device_jid)<=255 or any(ord(c)<33 or ord(c)==127 for c in device_jid)):
            raise ValueError()
        check()
        # SQLite documents this normalization for deserialize. Only an isolated
        # memory copy changes, after caller verification of the original hash.
        # The caller must separately reject every WAL/SHM/journal archive member.
        copy=bytearray(data);copy[18]=copy[19]=1
        database=sqlite3.connect(':memory:')
        database.deserialize(copy)
        del copy
        database.execute('PRAGMA temp_store=MEMORY')
        database.execute('PRAGMA trusted_schema=OFF')
        database.execute('PRAGMA query_only=ON')
        def progress():
            try:check();return 0
            except Exception:return 1
        database.set_progress_handler(progress,1000)
        rows=database.execute('PRAGMA integrity_check').fetchmany(2)
        check()
        if rows!=[('ok',)]:raise ValueError()
        # integrity_check deliberately does not report foreign-key violations.
        # Inspect the isolated image only; never repair or delete orphan rows.
        if database.execute('PRAGMA foreign_key_check').fetchmany(1):raise ValueError()
        check()
        if kind is not None:_managed_schema(database,kind,account,device_jid)
        elif account is not None:raise ValueError()
        check()
    except Exception:
        raise ValueError('SQLite image integrity unavailable') from None
    finally:
        if database is not None:database.close()


MANAGED_SCHEMAS = {
    'whatsapp': TABLE_COLUMNS,
    'media': {
        'transfers': {'job','account','request_key','fingerprint','size','sha256','expires','state','receipt'},
        'admissions': {'job','policy_fingerprint','accepted_at'},
        'media_intents': {'job','fingerprint'},
        'dispatch_identities': {'job','account','message_id','fingerprint'},
        'archive_reconciliations': {'job','previous_state','evidence','recorded_at'},
        'retired_transfers': {'job','retired_at'},
    },
    'maintenance': {
        'gate': {'id','account','phase','owner','release_evidence'},
        'work': {'id','kind','state','evidence','participant','local_id'},
        'cycles': {'id','released','evidence'},
        'supervision_runs': {'sequence','work_id'},
    },
    'invocation': {
        'binding': {'account'}, 'chats': {'chat','generation','state','batch'},
        'batches': {'id','state'}, 'items': {'batch','chat','generation'},
        'reviews': {'batch','outcome','evidence','snapshot'},
        'recovery_requests': {'id','batch','packet'},
    },
}


def _managed_schema(database,kind,account,device_jid=None):
    from cloud_account_observation import ROLES
    if kind not in MANAGED_SCHEMAS or account not in ROLES:raise ValueError()
    if kind in ('invocation','media','whatsapp') and account=='gateway':raise ValueError()
    for table,columns in MANAGED_SCHEMAS[kind].items():
        if database.execute('SELECT type FROM sqlite_schema WHERE name=?',(table,)).fetchall()!=[('table',)]:
            raise ValueError()
        # Names are exclusively from the source-owned constant above.
        actual={row[1] for row in database.execute('PRAGMA table_info('+table+')')}
        if actual!=columns:raise ValueError()
    if kind=='maintenance':
        rows=database.execute('SELECT id,account,phase FROM gate').fetchmany(2)
        if len(rows)!=1 or rows[0][0]!=1 or rows[0][1]!=account or rows[0][2] not in ('open','draining','held'):
            raise ValueError()
    elif kind=='whatsapp':
        # The caller supplies an independently verified exact device JID.
        # Do not infer it from a phone number, archive contents or account label.
        if device_jid is not None:
            rows=database.execute('SELECT jid FROM whatsmeow_device').fetchmany(2)
            if rows!=[(device_jid,)]:raise ValueError()
    elif kind=='media':
        for table in ('transfers','dispatch_identities'):
            if database.execute('SELECT 1 FROM '+table+' WHERE account IS NULL OR account != ? LIMIT 1',(account,)).fetchone() is not None:
                raise ValueError()
        # These source tables intentionally have no declared foreign keys.
        # Check the relationships required by the ledger's dispatch/retry logic
        # explicitly; PRAGMA foreign_key_check cannot establish them.
        for table in ('admissions','media_intents','dispatch_identities','archive_reconciliations','retired_transfers'):
            if database.execute('SELECT 1 FROM '+table+' r LEFT JOIN transfers t ON t.job=r.job '
                                'WHERE t.job IS NULL LIMIT 1').fetchone() is not None:
                raise ValueError()
        if database.execute('''SELECT 1 FROM dispatch_identities d
            JOIN transfers t ON t.job=d.job
            LEFT JOIN admissions a ON a.job=d.job
            LEFT JOIN media_intents i ON i.job=d.job
            WHERE d.account IS NOT t.account OR d.fingerprint IS NOT t.fingerprint
                OR a.job IS NULL OR i.job IS NULL LIMIT 1''').fetchone() is not None:
            raise ValueError()
    elif database.execute('SELECT account FROM binding').fetchmany(2)!=[(account,)]:
        raise ValueError()
