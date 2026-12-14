"""Install and upgrade the account registry and its member-policy schema."""
from assignments import install as install_assignments


def install(db):
    """Apply the registry schema within the caller's transaction."""
    db.execute('CREATE TABLE IF NOT EXISTS accounts '
               '(ref TEXT PRIMARY KEY, name TEXT NOT NULL, request_key TEXT UNIQUE NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS retired_account_requests (digest BLOB PRIMARY KEY NOT NULL)')

    db.execute('CREATE TABLE IF NOT EXISTS responder(id INTEGER PRIMARY KEY CHECK(id=1), mode TEXT NOT NULL,url TEXT NOT NULL,secret TEXT NOT NULL)')
    install_assignments(db)
    import context_repository
    context_repository.install(db)
    if 'accepted_id' not in {r[1] for r in db.execute('PRAGMA table_info(responder)')}:
        db.execute("ALTER TABLE responder ADD COLUMN accepted_id TEXT NOT NULL DEFAULT ''")

    db.execute('''CREATE TABLE IF NOT EXISTS account_chat_access (generation TEXT PRIMARY KEY REFERENCES accounts(request_key) ON DELETE CASCADE, role TEXT NOT NULL CHECK(role IN ('read','write')))''')
    db.execute("""CREATE TABLE IF NOT EXISTS voice_transcripts (
                generation TEXT NOT NULL REFERENCES accounts(request_key) ON DELETE CASCADE,
                chat TEXT NOT NULL, message TEXT NOT NULL, language TEXT NOT NULL,
                expires INTEGER NOT NULL, result TEXT NOT NULL,
                PRIMARY KEY(generation, chat, message, language))""")
    db.execute('CREATE INDEX IF NOT EXISTS voice_transcript_expiry ON voice_transcripts(expires)')
    db.execute('CREATE TABLE IF NOT EXISTS deleting (ref TEXT PRIMARY KEY)')

    db.execute("CREATE TABLE IF NOT EXISTS account_permissions ("
               "source TEXT REFERENCES accounts(request_key) ON DELETE CASCADE, "
               "target TEXT REFERENCES accounts(request_key) ON DELETE CASCADE, "
               "role TEXT NOT NULL CHECK(role IN ('read','write')), "
               "PRIMARY KEY(source,target), CHECK(source<>target))")

    if 'chat_scope' not in {r[1] for r in db.execute('PRAGMA table_info(account_permissions)')}:
        db.execute("ALTER TABLE account_permissions ADD COLUMN chat_scope TEXT NOT NULL DEFAULT 'approved' CHECK(chat_scope IN ('all','approved'))")

    _install_member_policy(db)
    _install_member_invocations(db)


def _install_member_policy(db):
    db.execute("""CREATE TABLE IF NOT EXISTS invocation_participants (
                id TEXT PRIMARY KEY, generation TEXT NOT NULL REFERENCES accounts(request_key) ON DELETE CASCADE,
                chat TEXT NOT NULL, participant TEXT NOT NULL, group_name TEXT NOT NULL,
                participant_name TEXT NOT NULL, UNIQUE(generation,chat,participant))""")

    if 'created_at' not in {r[1] for r in db.execute('PRAGMA table_info(invocation_participants)')}:
        db.execute('ALTER TABLE invocation_participants ADD COLUMN created_at INTEGER NOT NULL DEFAULT 0')
        db.execute('UPDATE invocation_participants SET created_at=unixepoch()')

    db.execute("""CREATE TABLE IF NOT EXISTS invocation_topics (
                generation TEXT NOT NULL REFERENCES accounts(request_key) ON DELETE CASCADE,
                chat TEXT NOT NULL, topics TEXT NOT NULL, revision INTEGER NOT NULL,
                PRIMARY KEY(generation,chat))""")

    db.execute('CREATE TABLE IF NOT EXISTS member_defaults (generation TEXT PRIMARY KEY REFERENCES accounts(request_key) ON DELETE CASCADE, revision INTEGER NOT NULL,rules TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS flat_member_grants (grant_id TEXT PRIMARY KEY REFERENCES invocation_participants(id) ON DELETE CASCADE)')
    db.execute("""CREATE TABLE IF NOT EXISTS invocation_member_rules (
                grant_id TEXT PRIMARY KEY REFERENCES invocation_participants(id) ON DELETE CASCADE,
                revision INTEGER NOT NULL, rules TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS invocation_permission_requests (
                id TEXT PRIMARY KEY,generation TEXT NOT NULL REFERENCES accounts(request_key) ON DELETE CASCADE,
                chat TEXT NOT NULL,participant TEXT NOT NULL,group_name TEXT NOT NULL,participant_name TEXT NOT NULL,
                action TEXT NOT NULL,prior TEXT,expires INTEGER NOT NULL,
                UNIQUE(generation,chat,participant,action))""")


def _install_member_invocations(db):
    db.execute("""CREATE TABLE IF NOT EXISTS member_invocations (
                ref TEXT PRIMARY KEY, generation TEXT NOT NULL REFERENCES accounts(request_key) ON DELETE CASCADE,
                chat TEXT NOT NULL, participant TEXT NOT NULL, grant_id TEXT NOT NULL, topic_revision INTEGER NOT NULL,
                message TEXT NOT NULL, kind TEXT NOT NULL, source_time TEXT NOT NULL, expires INTEGER NOT NULL,
                state TEXT NOT NULL DEFAULT 'pending',
                UNIQUE(generation,chat,participant,message,kind,source_time))""")
    columns = {r[1] for r in db.execute('PRAGMA table_info(member_invocations)')}
    if 'feedback_until' not in columns:
        db.execute('ALTER TABLE member_invocations ADD COLUMN feedback_until INTEGER NOT NULL DEFAULT 0')
    if 'next_wake' not in columns:
        db.execute('ALTER TABLE member_invocations ADD COLUMN next_wake INTEGER NOT NULL DEFAULT 0')
    if 'wake_bot' not in columns:
        db.execute("ALTER TABLE member_invocations ADD COLUMN wake_bot TEXT NOT NULL DEFAULT ''")
    if 'receipt' not in columns:
        db.execute('ALTER TABLE member_invocations ADD COLUMN receipt TEXT')
    if 'rule_revision' not in columns:
        db.execute('ALTER TABLE member_invocations ADD COLUMN rule_revision INTEGER NOT NULL DEFAULT 0')
    db.execute("""CREATE TABLE IF NOT EXISTS member_policy_reads (
                event_ref TEXT PRIMARY KEY REFERENCES member_invocations(ref) ON DELETE CASCADE,
                owner TEXT NOT NULL, grant_id TEXT NOT NULL, topic_revision INTEGER NOT NULL,
                rule_revision INTEGER NOT NULL, proof_hash TEXT NOT NULL)""")
    # The ordinary policy token covers source text. Pin the default revision
    # at the same moment, without extending old proofs across an upgrade.
    db.execute("""CREATE TABLE IF NOT EXISTS member_policy_default_reads (
                event_ref TEXT PRIMARY KEY REFERENCES member_policy_reads(event_ref) ON DELETE CASCADE,
                revision INTEGER NOT NULL)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS member_policy_default_pin AFTER INSERT ON member_policy_reads
                BEGIN
                    INSERT OR REPLACE INTO member_policy_default_reads(event_ref,revision)
                    SELECT NEW.event_ref,coalesce(d.revision,0) FROM member_invocations i
                    LEFT JOIN member_defaults d ON d.generation=i.generation WHERE i.ref=NEW.event_ref;
                END""")
    # Never cascade from a policy read or grant. Rotation and revocation must
    # leave the original event fenced against a second external dispatch.
    db.execute("""CREATE TABLE IF NOT EXISTS member_project_requests (
                event_ref TEXT PRIMARY KEY REFERENCES member_invocations(ref) ON DELETE CASCADE,
                correlation TEXT NOT NULL UNIQUE, language TEXT NOT NULL,
                claim_hash TEXT NOT NULL, answer_hash TEXT,
                state TEXT NOT NULL CHECK(state IN ('reserved','uncertain','rejected','ready','consumed')))""")
    if 'kind' in {r[1] for r in db.execute('PRAGMA table_info(member_project_requests)')}:
        # Keep prior event reservations. Results from the old selector contract
        # cannot authorize a new release or a second dispatch.
        db.execute("UPDATE member_project_requests SET state='rejected' WHERE state IN ('ready','reserved')")
        db.execute('ALTER TABLE member_project_requests DROP COLUMN kind')
    # Pin/default changes also cover saved credentials and responder switches made
    # between wakes. A prepared (unsent) job can transfer; a dispatched one cannot.
    owner_sql = """coalesce((SELECT selection FROM automation_assignments
                WHERE key='personal-whatsapp-assistant' AND selection IN ('dot','grok')),
                (SELECT mode FROM responder WHERE id=1),'dot')"""
    for table in ('responder','automation_assignments'):
        for change in ('INSERT','UPDATE','DELETE'):
            key = 'OLD' if change=='DELETE' else 'NEW'
            when = f"WHEN {key}.key='personal-whatsapp-assistant'" if table=='automation_assignments' else ''
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS member_handoff_{table}_{change} AFTER {change} ON {table}
                        {when} BEGIN
                        UPDATE member_invocations SET state='pending',wake_bot='',next_wake=0
                        WHERE state='preparing' AND ref IN (SELECT event_ref FROM member_policy_reads WHERE owner<>{owner_sql});
                        DELETE FROM member_policy_reads WHERE owner<>{owner_sql};
                        END""")
    db.execute('CREATE INDEX IF NOT EXISTS member_invocation_expiry ON member_invocations(expires)')
