"""Read models for the owner’s dashboard permission lists."""
from contextlib import closing
from dataclasses import dataclass

from account_delegation import delegations
from chat_permissions import account_role
import read_requests


@dataclass(frozen=True)
class DelegatedAccess:
    target: str
    label: str
    role: str
    all_chats: bool
    target_role: str
    rows: list


def named_reads(accounts, account_ref):
    with closing(accounts.connect()) as db:
        read_requests.tables(db)
        db.execute('BEGIN')
        rows=db.execute('SELECT r.id,a.name,r.label,r.alias,r.since,r.until,r.expires,r.quota,r.remaining,r.state,r.created '
            'FROM named_read_requests r JOIN accounts a ON a.ref=r.account AND a.request_key=r.generation '
            "WHERE r.state IN ('pending','approved') AND r.expires>unixepoch() AND r.remaining>0 "
            'AND a.ref NOT IN (SELECT ref FROM deleting) AND (? IS NULL OR a.ref=?) ORDER BY r.created DESC',(account_ref,account_ref)).fetchall()
        standing=db.execute('SELECT s.source_id,a.name,s.label,s.lookback,s.quota FROM named_read_standing s JOIN accounts a ON a.ref=s.account AND a.request_key=s.generation AND s.account NOT IN (SELECT ref FROM deleting) AND (? IS NULL OR a.ref=?)',(account_ref,account_ref)).fetchall()
    return rows, standing


def pending_count(accounts):
    with closing(accounts.connect()) as db:
        return db.execute("""SELECT count(*) FROM (
            SELECT account,generation FROM shared_chat_permissions WHERE state='pending'
            UNION ALL SELECT account,generation FROM named_read_requests
            WHERE state='pending' AND expires>unixepoch() AND remaining>0
        ) p JOIN accounts a ON a.ref=p.account AND a.request_key=p.generation
        WHERE a.ref NOT IN (SELECT ref FROM deleting)""").fetchone()[0]


def shared_permissions(accounts, account_ref):
    with closing(accounts.connect()) as db:
        return db.execute('''SELECT p.id,a.name,p.label,p.operation,p.state,p.updated FROM shared_chat_permissions p
            JOIN accounts a ON a.ref=p.account AND a.request_key=p.generation
            WHERE a.ref NOT IN (SELECT ref FROM deleting)
            AND (? IS NULL OR a.ref=?) ORDER BY CASE state WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END, updated DESC''',(account_ref,account_ref)).fetchall()


def delegated_permissions(accounts, source):
    items = []
    with closing(accounts.connect()) as db:
        db.execute('BEGIN')
        for grant in delegations(db, source):
            role = grant.role
            if role not in ('read', 'write'):
                continue
            target, generation = grant.account, grant.target_generation
            target_role = account_role(db,target,generation)
            rows = db.execute("""SELECT label,operation,NULL,NULL FROM shared_chat_permissions
                WHERE account=? AND generation=? AND state='approved' AND (operation='read' OR ?='write')
                UNION ALL SELECT label,'read',expires,remaining FROM named_read_requests
                WHERE account=? AND generation=? AND state='approved' AND expires>unixepoch() AND remaining>0
                UNION ALL SELECT label,'read',NULL,NULL FROM named_read_standing
                WHERE account=? AND generation=? ORDER BY 1""",
                (target,generation,role,target,generation,target,generation)).fetchall()
            items.append(DelegatedAccess(target, grant.name, role, grant.chat_scope == 'all', target_role, rows))
    return items
