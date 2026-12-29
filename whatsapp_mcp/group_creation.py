"""One explicit, unquoted owner text can create at most one group."""
from contextlib import closing
import hashlib
import json
import re
import time

import archive_client
from chat_permissions import account_role
from legacy_permissions import revoked_targets
from tool_failures import failure, outcome

MAX_INVITEES = 1023  # 1024 including the linked phone
MAX_NAME = 100
PAGE = 2048
# Extract phone evidence independently of the AI's formatting, name labels or order.
PHONE = re.compile(r'(?<![+0-9])(?:\+|00|972|0)[0-9](?:[ ().-]*[0-9]){6,}(?![0-9])')
HELP = ('Use a fresh owner text with the requested group name and contact names or complete phone numbers. '
        'Check ambiguous lines with the owner. Never infer a missing digit or create a subset.')


def parse(text, name, owner, *, with_contacts=False):
    if (name != name.strip() or not 1 <= len(name) <= MAX_NAME
            or any(ord(c)<32 or 127<=ord(c)<=159 for c in name) or name not in text):
        raise ValueError
    participants = set()
    excluded = 0
    # Ignore bidirectional layout marks often inserted when pasting from contacts.
    text = re.sub(r'[\u200e\u200f\u202a-\u202e\u2066-\u2069]', '', text)
    if re.search(r'(?:05[0-9]|\+[1-9][0-9]+)[ .-]*(?:\.{2,}|…|[xX*]{2,})',text):
        raise ValueError
    # A space can also separate two complete local numbers.
    text = re.sub(r'(?<![0-9])0([57][0-9]{8}|[23489][0-9]{7}) +(?=0[0-9])', r'0\1,', text)
    for match in PHONE.finditer(text):
        number = re.sub(r'[ ().-]', '', match[0])
        if number.startswith('00'):
            number = '+' + number[2:]
        elif number.startswith('972'):
            number = '+' + number
        elif number.startswith('0'):
            if not re.fullmatch(r'0(?:[57][0-9]{8}|[23489][0-9]{7})', number):
                raise ValueError
            number = '+972' + number[1:]
        if (not re.fullmatch(r'\+[1-9][0-9]{7,14}', number)
                or (number.startswith('+972') and not re.fullmatch(r'\+972(?:[57][0-9]{8}|[23489][0-9]{7})', number))):
            raise ValueError
        jid = number[1:] + '@s.whatsapp.net'
        if jid == owner or jid in participants:
            excluded += 1
        else:
            participants.add(jid)
    if len(participants) > MAX_INVITEES or (not participants and not with_contacts):
        raise ValueError
    return participants, excluded


def receipt(response, payload, excluded):
    data = response.get('structuredContent') or {}
    jid = data.get('jid')
    if (response.get('isError') or not isinstance(jid,str)
            or not re.fullmatch(r'[0-9]+(?:-[0-9]+)?@g\.us', jid) or data.get('name') != payload['name']):
        raise ValueError
    # Never expose unrequested member identities, provider messages or contact labels.
    members = {}
    for row in data.get('members') or []:
        if not isinstance(row,dict) or not isinstance(row.get('jid'),str):
            continue
        key = row['jid']
        members[key] = row if key not in members else {}
    refused, unknown = [], []
    for index, phone in enumerate(payload['participants'], 1):
        row = members.get(phone,{})
        if row.get('added') is True and not row.get('error'):
            continue
        if (row.get('added') is False and row.get('error')
                and row['error'] != 'WhatsApp did not report this member'):
            refused.append(index)
        else:
            unknown.append(index)
    return dict(state='created', jid=jid, name=payload['name'], excluded_count=excluded,
                added_count=len(payload['participants'])-len(refused)-len(unknown),
                refused_count=len(refused), unknown_count=len(unknown),
                refused_positions=refused, unknown_positions=unknown, automatic_retry=False)


def uncertain():
    return failure('GROUP_CREATION_UNCERTAIN','Creation may have succeeded. No verified group receipt.',
                   next_step='Check WhatsApp for the group. Never recreate it automatically.',automatic_retry=False)


def request(adapter, parent, args, names):
    ref, gen = adapter.ref, adapter.generation
    origin, mid = args['chat_jid'], args['message_id']
    job = hashlib.sha256(json.dumps(['create_group',gen,origin,mid]).encode()).hexdigest()
    with adapter.workers.account_locks[ref], closing(adapter.accounts.connect()) as db, db:
        def allowed():
            adapter.guard(db,None,'create_group')
            return account_role(db,ref,gen) == 'write'

        db.execute('BEGIN')
        if not allowed():
            return failure('GROUP_WRITE_REQUIRED','Group creation requires account-wide Write on this account.')
        event = db.execute("""SELECT unixepoch(e.source_time) FROM invocation_queue q
            JOIN invocation_event_refs e ON e.ref=q.event_ref WHERE q.action=? AND e.kind='new'""",
            (parent,)).fetchone()
        if not event:
            return failure('INVALID_GROUP_REQUEST',HELP)
        db.commit()
        contacts = args.get('contact_names', [])
        owner = archive_client.paired_identity(adapter.workers.storage,ref) if contacts else None
        if contacts and not owner:
            return failure('GROUP_WORKER_UNAVAILABLE','Verify the linked account before resolving contacts.')
        source = archive_client.query(adapter.workers.storage,ref,dict(operation='verify_invocation',
            kind='new',source_seconds=event[0],jid=origin,message_id=mid,names=names,
            include_source_text=True,plain_group=True,group_contacts=contacts,
            group_title=args.get('name'),group_owner=owner))
        if source.get('verified') is not True or not isinstance(source.get('source_text'),str):
            return failure('INVALID_GROUP_REQUEST',HELP)
        text = source['source_text']
        if args['operation'] == 'group_source':
            start = args['offset']
            db.execute('BEGIN')
            if not allowed() or not 0 <= start < len(text):
                return failure('GROUP_SOURCE_UNAVAILABLE','Check the current grant and original source offset.')
            end = min(start+PAGE,len(text))
            return outcome(dict(offset=start,source_text=text[start:end],source_length=len(text),
                                next_offset=end if end < len(text) else None),False)
        owner = owner or archive_client.paired_identity(adapter.workers.storage,ref)
        worker = adapter.workers.running.get(ref)
        if not owner or not getattr(worker,'standing_text_key','') or worker.process.poll() is not None:
            return failure('GROUP_WORKER_UNAVAILABLE','Verify the linked owner and writable account worker.')
        try:
            participants, excluded = parse(text,args['name'],owner,with_contacts=bool(contacts))
        except ValueError:
            return failure('INVALID_GROUP_REQUEST',HELP)
        # Preserve the AI-reviewed order, but require exact set equality to the
        # normalized owner input. Never let a truncated model result create a subset.
        submitted = [number[1:]+'@s.whatsapp.net' for number in args.get('participants',[])]
        if len(submitted) != len(participants) or set(submitted) != participants:
            return failure('GROUP_ROSTER_MISMATCH','The reviewed phone list differs from the owner message. Nothing created by this call.',
                           next_step='Check all lines. Ask for a fresh corrected command if unclear. Never guess.')
        identities = set()
        if contacts:
            matches = source.get('group_matches')
            if not isinstance(matches, list) or len(matches) != len(contacts):
                return failure('INVALID_GROUP_REQUEST',HELP)
            for index, match in enumerate(matches, 1):
                if not match:
                    return failure('GROUP_CONTACT_UNRESOLVED',
                                   f'Contact {index} could not be identified uniquely. No group created.',
                                   next_step='Ask for a fresh complete request with a more specific saved name or number for this entry.',
                                   automatic_retry=False)
                identities.update(match)
                if match[0] in participants:
                    excluded += 1
                else:
                    participants.add(match[0])
                    submitted.append(match[0])
            if len(submitted) > MAX_INVITEES:
                return failure('INVALID_GROUP_REQUEST','A group can include up to 1023 invitees plus the creator.')
        payload = dict(name=args['name'],participants=submitted)

        def check():
            if (not allowed() or revoked_targets(db,ref,gen,'send_message','recipient').intersection(participants | identities)
                    or any(not adapter._readable(db, (ref,gen,adapter.alias(jid)), jid) for jid in identities)):
                raise ValueError('Current group Write required')
        db.execute('BEGIN IMMEDIATE')
        check()
        digest = hashlib.sha256(json.dumps(payload).encode()).hexdigest()
        row = db.execute('SELECT receipt,alias FROM owner_request_jobs WHERE id=?',(job,)).fetchone()
        if row:
            return outcome(json.loads(row[0]),False) if row[0] and row[1]==digest else uncertain()
        # Persist the claim before transport. No raw numbers in the journal.
        db.execute("""INSERT INTO owner_request_jobs VALUES(?,?,?,?,?,?,0,NULL,NULL,'dispatching',NULL,?)""",
                   (job,gen,origin,parent,'',digest,int(time.time())))
        db.commit()
        try:
            db.execute('BEGIN IMMEDIATE')
            check()
            reply = adapter.writer._dispatch(db,'create_group',payload,native=True,standing=True)
            result = receipt(reply,payload,excluded)
            if not db.in_transaction:
                db.execute('BEGIN IMMEDIATE')
            db.execute("UPDATE owner_request_jobs SET state='created',destination=?,receipt=? WHERE id=?",
                       (result['jid'],json.dumps(result),job))
            db.commit()
            return outcome(result,False)
        except Exception:
            db.rollback()
            db.execute("UPDATE owner_request_jobs SET state='uncertain' WHERE id=? AND state='dispatching'",(job,))
            return uncertain()
