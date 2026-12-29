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
    return explicit_numbers(text,owner,with_contacts)


def explicit_numbers(text, owner, with_contacts):
    participants = {}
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
            participants[jid] = None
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


def digest(value):
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()


def stale():
    return failure('GROUP_REVIEW_STALE','Group review expired, changed or belongs to a different request.',
                   next_step='Stop. Check for an existing group before requesting a fresh complete command.',
                   automatic_retry=False)


REVIEW_SECONDS = 24 * 60 * 60


def pending_review(db, gen, origin):
    row = db.execute("""SELECT draft FROM group_reviews r JOIN invocation_delivery d ON d.action=r.parent
        WHERE r.generation=? AND r.origin=? AND r.expires>unixepoch() AND r.ready_parent IS NULL
        AND d.state='confirmed' AND d.receipt IS NOT NULL
        AND NOT EXISTS (SELECT 1 FROM owner_request_jobs WHERE id=r.draft)""",(gen,origin)).fetchone()
    return row[0] if row else None


def request(adapter, parent, args, names):
    ref, gen = adapter.ref, adapter.generation
    origin, mid = args['chat_jid'], args['message_id']
    job = digest(['create_group',gen,origin,mid])
    resolving = args['operation'] == 'resolve_group'
    draft = args.get('draft_id')
    final = draft and args['operation'] == 'create_group'
    clarification = ''
    contacts = args.get('contact_names', [])
    submitted = [number[1:]+'@s.whatsapp.net' for number in args.get('participants',[])]
    with adapter.workers.account_locks[ref], closing(adapter.accounts.connect()) as db, db:
        def allowed():
            adapter.guard(db,None,'create_group')
            return account_role(db,ref,gen) == 'write'

        def review():
            return db.execute("""SELECT draft,mid,stamp,parent,source_hash,request_hash,ready_parent,
                roster_hash,proof,excluded,expires FROM group_reviews WHERE generation=? AND origin=?
                AND expires>unixepoch()""",(gen,origin)).fetchone()

        db.execute('BEGIN')
        if not allowed():
            return failure('GROUP_WRITE_REQUIRED','Group creation requires account-wide Write on this account.')
        event = db.execute("""SELECT unixepoch(e.source_time) FROM invocation_queue q
            JOIN invocation_event_refs e ON e.ref=q.event_ref WHERE q.action=? AND e.kind='new'""",
            (parent,)).fetchone()
        if not event:
            return failure('INVALID_GROUP_REQUEST',HELP)
        stamp = event[0]
        prior = review()
        original_parent = parent
        if draft:
            if not prior or prior[0] != draft:
                return stale()
            job, original_mid, original_stamp, original_parent = prior[:4]
            if final and (prior[6] != parent or prior[7] != digest([args['name'],submitted])):
                return stale()
            if resolving and prior[5] != digest([args['name'],contacts]):
                return stale()
            if original_mid != mid:
                if prior[6] and prior[6] != parent:
                    return stale()
                if not db.execute("""SELECT 1 FROM invocation_delivery WHERE action=?
                        AND state='confirmed' AND receipt IS NOT NULL""",(original_parent,)).fetchone():
                    return stale()
                current = archive_client.query(adapter.workers.storage,ref,dict(operation='verify_invocation',
                    kind='new',source_seconds=stamp,jid=origin,message_id=mid,names=names,
                    include_source_text=True,plain_group=True,group_followup=True))
                if current.get('verified') is not True or stamp < original_stamp:
                    return stale()
                clarification = current.get('source_text', '')
            mid, stamp = original_mid, original_stamp
        elif prior and prior[0] == job and not resolving and args['operation']=='create_group':
            return stale()
        db.commit()
        owner = archive_client.paired_identity(adapter.workers.storage,ref) if contacts or draft else None
        if (contacts or draft) and not owner:
            return failure('GROUP_WORKER_UNAVAILABLE','Verify the linked account before resolving contacts.')
        clarified = {}
        if clarification and resolving:
            try:
                clarified, _ = explicit_numbers(clarification, owner, True)
            except ValueError:
                return failure('INVALID_GROUP_REQUEST',HELP)
        source = archive_client.query(adapter.workers.storage,ref,dict(operation='verify_invocation',
            kind='new',source_seconds=stamp,jid=origin,message_id=mid,names=names,
            include_source_text=True,plain_group=True,group_contacts=contacts,group_hints=args.get('contact_hints'),
            group_title=args.get('name'),group_owner=owner,clarified=list(clarified),group_review=submitted if final else None))
        if source.get('verified') is not True or not isinstance(source.get('source_text'),str):
            return failure('INVALID_GROUP_REQUEST',HELP)
        text = source['source_text']
        if draft and prior[4] != digest([owner,text]):
            return stale()
        if args['operation'] == 'group_source':
            start = args['offset']
            db.execute('BEGIN')
            if not allowed() or (draft and review()!=prior) or not 0 <= start < len(text):
                return failure('GROUP_SOURCE_UNAVAILABLE','Check the current grant and original source offset.')
            end = min(start+PAGE,len(text))
            return outcome(dict(offset=start,source_text=text[start:end],source_length=len(text),
                                next_offset=end if end < len(text) else None),False)
        owner = owner or archive_client.paired_identity(adapter.workers.storage,ref)
        worker = adapter.workers.running.get(ref)
        if not owner or not getattr(worker,'standing_text_key','') or worker.process.poll() is not None:
            return failure('GROUP_WORKER_UNAVAILABLE','Verify the linked owner and writable account worker.')
        try:
            numbers, excluded = parse(text,args['name'],owner,with_contacts=bool(contacts or final))
        except ValueError:
            return failure('INVALID_GROUP_REQUEST',HELP)
        participants = set(numbers)
        if resolving:
            submitted = list(numbers)
        elif not final and (len(submitted) != len(participants) or set(submitted) != participants):
            return failure('GROUP_ROSTER_MISMATCH','The reviewed phone list differs from the owner message. Nothing created by this call.',
                           next_step='Check all lines. Ask for a fresh corrected command if unclear. Never guess.')
        identities, proofs, unresolved = set(), {}, []
        directory = source.get('group_matches') or {}
        if final:
            rows = directory.get('review',[])
            if len(rows) != len(submitted):
                return stale()
            expected = json.loads(prior[8])
            for index, fingerprint in expected.items():
                binding, actual = rows[int(index)]
                if actual != fingerprint:
                    return stale()
                identities.update(binding)
            excluded = prior[9]
        if contacts:
            matches = directory.get('matches',[])
            if len(matches) != len(contacts):
                return failure('INVALID_GROUP_REQUEST',HELP)
            for index, match in enumerate(matches, 1):
                if not match:
                    if resolving:
                        unresolved.append(index)
                        continue
                    return failure('GROUP_CONTACT_UNRESOLVED',
                                   f'Contact {index} could not be identified uniquely. No group created.',
                                   next_step='Ask for a more specific saved name or number for this entry.',
                                   automatic_retry=False)
                identities.update(match)
                proofs[match[0]] = directory['proofs'][index-1]
                if match[0] in participants:
                    excluded += 1
                else:
                    participants.add(match[0])
                    submitted.append(match[0])
            if len(submitted) > MAX_INVITEES:
                return failure('INVALID_GROUP_REQUEST','A group can include up to 1023 invitees plus the creator.')
        payload = dict(name=args['name'],participants=submitted)

        def readable(binding):
            return all(adapter._readable(db,(ref,gen,adapter.alias(jid)),jid) for jid in binding)

        def check():
            if (not allowed() or revoked_targets(db,ref,gen,'send_message','recipient').intersection(set(submitted) | identities)
                    or not readable(identities)):
                raise ValueError('Current group Write required')
            if draft and review() != prior:
                raise ValueError('Review changed')

        db.execute('BEGIN IMMEDIATE')
        check()
        payload_hash = digest(payload)
        row = db.execute('SELECT receipt,alias FROM owner_request_jobs WHERE id=?',(job,)).fetchone()
        if row:
            return outcome(json.loads(row[0]),False) if not resolving and row[0] and row[1]==payload_hash else uncertain()
        if resolving:
            if prior != review():
                return stale()
            if not draft and prior and prior[0] == job and prior[5] != digest([args['name'],contacts]):
                return stale()
            blocked = revoked_targets(db,ref,gen,'send_message','recipient')
            pending = [dict(index=i,options=[label for binding,label in directory['options'][i-1]
                        if not blocked.intersection(binding) and readable(binding)]) for i in unresolved]
            # Store only source references and digests, never names or a roster.
            evidence = {i:proofs[jid] for i,jid in enumerate(submitted) if jid in proofs}
            expires = prior[10] if prior and prior[0]==job else int(time.time())+REVIEW_SECONDS
            db.execute('INSERT OR REPLACE INTO group_reviews VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (gen,origin,job,mid,stamp,original_parent,digest([owner,text]),digest([args['name'],contacts]),
                        None if pending else parent, None if pending else digest([args['name'],submitted]),
                        json.dumps(evidence),excluded,expires))
            if pending:
                return outcome(dict(state='needs_clarification',draft_id=job,unresolved=pending,
                                    next_step='Ask about all unresolved positions together. Never send a subset.'),False)
            return outcome(dict(state='ready',draft_id=job,participants=['+'+jid.split('@')[0] for jid in submitted],
                                excluded_count=excluded),False)
        # Persist the claim before transport. No raw numbers in the journal.
        db.execute("""INSERT INTO owner_request_jobs VALUES(?,?,?,?,?,?,0,NULL,NULL,'dispatching',NULL,?)""",
                   (job,gen,origin,parent,'',payload_hash,int(time.time())))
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
