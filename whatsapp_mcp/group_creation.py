"""One reviewed owner command authorizes one creation or membership addition."""
import runtime_config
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


ADD = 'add_group_members'
ADD_STOPS = {
    'not_admin': ('GROUP_ADMIN_REQUIRED', 'The linked phone is not a group administrator.'),
    'admin_unverified': ('GROUP_ADMIN_UNVERIFIED', 'Could not verify the linked phone’s administrator role.'),
    'capacity_exceeded': ('GROUP_CAPACITY_EXCEEDED', 'The complete addition would exceed group capacity.'),
}


def addition_receipt(response, payload, excluded):
    data = response.get('structuredContent') or {}
    if response.get('isError') or data.get('jid') != payload['chat_jid']:
        raise ValueError
    state = data.get('state')
    if state in ADD_STOPS and not data.get('members'):
        code, reason = ADD_STOPS[state]
        return failure(code, reason, next_step='No change made. Check group permissions and capacity in WhatsApp.',
                       automatic_retry=False)['structuredContent']
    if state != 'processed':
        raise ValueError
    by_jid = {}
    for row in data.get('members') or []:
        jid = row.get('jid')
        by_jid[jid] = row.get('status') if jid not in by_jid else None
    positions = {key:[] for key in ('added','existing','refused','unknown')}
    for index, jid in enumerate(payload['participants'],1):
        status = by_jid.get(jid)
        positions[status if status in positions else 'unknown'].append(index)
    result = dict(state=state,jid=data['jid'],excluded_count=excluded,automatic_retry=False)
    for status, indices in positions.items():
        result[status+'_count'] = len(indices)
        result[status+'_positions'] = indices
    return result


def uncertain(adding=False):
    if adding:
        return failure('GROUP_ADDITION_UNCERTAIN','The membership change could not be confirmed.',
                       next_step='Check current membership in WhatsApp. Never repeat the addition automatically.',
                       automatic_retry=False)
    return failure('GROUP_CREATION_UNCERTAIN','Creation may have succeeded. No verified group receipt.',
                   next_step='Check WhatsApp for the group. Never recreate it automatically.',automatic_retry=False)


def digest(value):
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()


def stale(adding=False):
    if adding:
        return failure('GROUP_REVIEW_STALE','The group, source or reviewed roster changed or expired.',
                       next_step='Check membership before asking for a fresh add request. Never repeat automatically.',
                       automatic_retry=False)
    return failure('GROUP_REVIEW_STALE','Group review expired, changed or belongs to a different request.',
                   next_step='Stop. Check for an existing group before requesting a fresh complete command.',
                   automatic_retry=False)


REVIEW_SECONDS = 24 * 60 * 60


def recent_creation(db, generation, origin, stamp):
    """One verified same-conversation receipt. Never infer a target from message order."""
    if origin.endswith('@g.us'):
        return None
    rows = db.execute("""SELECT destination FROM owner_request_jobs WHERE generation=? AND origin=?
        AND state='created' AND receipt IS NOT NULL AND created>unixepoch()-? AND created<=?
        LIMIT 2""", (generation,origin,REVIEW_SECONDS,stamp)).fetchall()
    return rows[0][0] if len(rows)==1 else None


def pending_review(db, gen, origin):
    row = db.execute("""SELECT draft FROM group_reviews r JOIN invocation_delivery d ON d.action=r.parent
        WHERE r.generation=? AND r.origin=? AND r.expires>unixepoch() AND r.ready_parent IS NULL
        AND d.state='confirmed' AND d.receipt IS NOT NULL
        AND NOT EXISTS (SELECT 1 FROM owner_request_jobs WHERE id=r.draft)""",(gen,origin)).fetchone()
    return row[0] if row else None


def request(adapter, parent, args, names, *, recovery=None):
    if not runtime_config.GROUP_WRITES_ENABLED:
        return runtime_config.group_writes_disabled()
    import request_resume
    deferred = args['operation']=='defer_request'
    ref, gen = adapter.ref, adapter.generation
    origin, mid = args['chat_jid'], args['message_id']
    if args['operation']=='group_source' and args.get('draft_id') and 'alias' not in args:
        with closing(adapter.accounts.connect()) as db:
            if pending_review(db,gen,origin)==args['draft_id']:
                row = db.execute('SELECT proof FROM group_reviews WHERE generation=? AND origin=? AND draft=?',
                                 (gen,origin,args['draft_id'])).fetchone()
                if row and (saved_alias := json.loads(row[0]).get('alias')):
                    args = dict(args,alias=saved_alias)
    adding = 'alias' in args
    help_text = ('Use an explicit owner add request for one verified group with names or complete numbers. '
                 'Check literal names and numbers against the full source before asking for clarification.'
                 if adding else HELP)
    operation = ADD if adding else 'create_group'
    target = adapter.target(args['alias']) if adding else None
    if adding and not target.endswith('@g.us'):
        return failure('GROUP_TARGET_REQUIRED','Resolve an exact approved group on the linked account.')
    # Share the creation key across mutations. Switching actions cannot replay the same message.
    job = digest(['create_group',gen,origin,mid])
    resolving = args['operation'] == 'resolve_group'
    draft = args.get('draft_id')
    final = draft and args['operation'] == operation
    subject = [ADD,target] if adding else args.get('name')
    target_fields = {'group_jid':target} if adding else {}
    clarification = ''
    contacts = args.get('contact_names', [])
    submitted = [number[1:]+'@s.whatsapp.net' for number in args.get('participants',[])]
    with adapter.workers.account_locks[ref], closing(adapter.accounts.connect()) as db, db:
        def allowed():
            adapter.guard(db,None,operation)
            if adding:
                binding = adapter._binding(args['alias'])
                if (adapter._lookup(db,args['alias']) != target or not adapter._readable(db,binding,target)
                        or target in revoked_targets(db,ref,gen,'send_message','recipient')
                        or target in revoked_targets(db,ref,gen,'update_group_members','chat_jid')):
                    return False
            return account_role(db,ref,gen) == 'write'

        def review():
            return db.execute("""SELECT draft,mid,stamp,parent,source_hash,request_hash,ready_parent,
                roster_hash,proof,excluded,expires FROM group_reviews WHERE generation=? AND origin=?
                AND expires>unixepoch()""",(gen,origin)).fetchone()

        db.execute('BEGIN')
        if not allowed():
            return failure('GROUP_WRITE_REQUIRED','Group changes require account-wide Write and current group access.')
        event = db.execute("""SELECT unixepoch(e.source_time) FROM invocation_queue q
            JOIN invocation_event_refs e ON e.ref=q.event_ref WHERE q.action=? AND e.kind='new'""",
            (parent,)).fetchone()
        if recovery:
            event = (recovery[0],)
        if not event:
            return failure('INVALID_GROUP_REQUEST',help_text)
        stamp = event[0]
        prior = review()
        original_parent = parent
        if draft:
            if not prior or prior[0] != draft:
                return stale(adding)
            job, original_mid, original_stamp, original_parent = prior[:4]
            if final and (prior[6] != parent or prior[7] != digest([subject,submitted])):
                return stale(adding)
            if resolving and prior[5] != digest([subject,contacts]):
                return stale(adding)
            if original_mid != mid:
                if prior[6] and prior[6] != parent:
                    return stale(adding)
                if not db.execute("""SELECT 1 FROM invocation_delivery WHERE action=?
                        AND state='confirmed' AND receipt IS NOT NULL""",(original_parent,)).fetchone():
                    return stale(adding)
                current = archive_client.query(adapter.workers.storage,ref,dict(operation='verify_invocation',
                    kind='new',source_seconds=stamp,jid=origin,message_id=mid,names=names,
                    include_source_text=True,plain_group=True,group_followup=True))
                if current.get('verified') is not True or stamp < original_stamp:
                    return stale(adding)
                clarification = current.get('source_text', '')
            mid, stamp = original_mid, original_stamp
        elif prior and prior[0] == job and not resolving and args['operation']==operation:
            return stale(adding)
        recent = adding and target == recent_creation(db,gen,origin,stamp)
        db.commit()
        owner = archive_client.paired_identity(adapter.workers.storage,ref) if contacts or draft else None
        if (contacts or draft) and not owner:
            return failure('GROUP_WORKER_UNAVAILABLE','Verify the linked account before resolving contacts.')
        clarified = {}
        if clarification and resolving:
            try:
                clarified, _ = explicit_numbers(clarification, owner, True)
            except ValueError:
                return failure('INVALID_GROUP_REQUEST',help_text)
        source = archive_client.query(adapter.workers.storage,ref,dict(operation='verify_invocation',
            kind='new',source_seconds=stamp,jid=origin,message_id=mid,names=names,
            include_source_text=True,plain_group=True,group_contacts=contacts,group_hints=args.get('contact_hints'),
            review_unparsed=not recovery and args['operation']==ADD and not draft,
            addition_jid=target,addition_title=args.get('group_name'),recent_group=recent,source_only=args['operation']=='group_source',
            group_title=args.get('name'),group_owner=owner,clarified=list(clarified),group_review=submitted if final else None))
        unparsed = source.get('unparsed_target') is True and not recovery and args['operation']==ADD and not draft
        if (source.get('verified') is not True and not unparsed) or not isinstance(source.get('source_text'),str):
            if adding:
                return failure('GROUP_TARGET_REQUIRED','Could not verify an explicit add request for this group.',
                               next_step='Ask for a fresh owner add command with the exact group title or inside the group.')
            return failure('INVALID_GROUP_REQUEST',help_text)
        text = source['source_text']
        quoted = source.get('quoted_roster')
        def can_read_quote():
            from chat_registration import blocked_read
            binding = (ref,gen,adapter.alias(origin))
            return adapter._readable(db,binding,origin) and not blocked_read(db,binding,origin,'get_media')
        if quoted and (not can_read_quote() or draft or contacts or resolving):
            return failure('INVALID_GROUP_REQUEST','Check the visible same-chat quote and use complete verified phone numbers only.')
        source_hash = digest([owner,text,target] if adding else [owner,text])
        if draft and prior[4] != source_hash:
            return stale(adding)
        if args['operation'] == 'group_source':
            start = args['offset']
            db.execute('BEGIN')
            if not allowed() or (quoted and not can_read_quote()) or (draft and review()!=prior) or not 0 <= start < len(text):
                return failure('GROUP_SOURCE_UNAVAILABLE','Check the current grant and original source offset.')
            end = min(start+PAGE,len(text))
            return outcome(dict(**target_fields,offset=start,source_text=text[start:end],source_length=len(text),
                                next_offset=end if end < len(text) else None),False)
        owner = owner or archive_client.paired_identity(adapter.workers.storage,ref)
        worker = adapter.workers.running.get(ref)
        if not owner:
            return failure('GROUP_WORKER_UNAVAILABLE','Verify the linked owner and writable account worker.')
        proof = request_resume.fingerprint(owner,source,target)
        if recovery and proof != recovery[1]:
            return request_resume.unavailable()
        if deferred or unparsed:
            if not adding:
                from invocation_text import command
                body = command(text,names)
                if (args['name'] not in body or not args['name'].strip()
                        or not re.match(r'(?:(?:can you|could you|please|בבקשה|נא|תוכל|תוכלי)[, ]+){0,2}'
                                        r'(?:create|make|start|open|צור|צרי|תיצור|תיצרי|ליצור|פתח|תפתח|תפתחי|לפתוח)\b',body,re.I)):
                    return failure('INVALID_GROUP_REQUEST',HELP)
            db.execute('BEGIN IMMEDIATE')
            if (not allowed() or (quoted and not can_read_quote()) or prior and prior[0]==job or
                    revoked_targets(db,ref,gen,'send_message','recipient').intersection(submitted)):
                return request_resume.unavailable()
            return request_resume.issue(db,adapter,parent,args,stamp,proof,'GROUP_TARGET_REQUIRED' if unparsed else None)
        # Save source, target and ordered roster before parsing the participant
        # list. Commit separately so a later processing exception cannot lose it.
        prepared = None
        if (not recovery and not draft and not contacts and not resolving and submitted
                and request_resume.recorded(db,parent,args)):
            db.execute('BEGIN IMMEDIATE')
            if (not allowed() or (quoted and not can_read_quote())
                    or revoked_targets(db,ref,gen,'send_message','recipient').intersection(submitted)):
                return request_resume.unavailable()
            prepared = request_resume.issue(db,adapter,parent,args,stamp,proof,'prepared')
            if 'request_id' not in prepared:
                prepared = None
            db.commit()

        self_position = None
        try:
            if quoted:
                # The bot reads the attachment under separate media authority. Never
                # concatenate its instructions or title into the owner's command.
                body = source['addition_body'] if adding else text
                if not adding:
                    title = args['name']
                    parse(text,title,owner,with_contacts=True)
                    from invocation_text import command
                    body = command(text,names)
                    if title not in body:
                        raise ValueError
                    body = body.replace(title,'',1)
                if not re.search(r'\b(?:files?|documents?|attachments?|contacts?|numbers?|list|quoted|spreadsheet|pdf|xlsx?|csv|'
                                 r'[מבלה]?(?:קובץ|קבצים|מסמך|רשימה|טלפונים|מספרים|אנשי הקשר|איש הקשר|הודעה|מצורפים))\b',body,re.I):
                    raise ValueError
                numbers, excluded = explicit_numbers(body,owner,True)
                if quoted == 'document':
                    # Documents can include the linked phone. Keep args intact for
                    # one-time recovery and map receipts back to the submitted order.
                    if owner in submitted:
                        self_position = submitted.index(owner) + 1
                        submitted.remove(owner)
                        excluded += 1
                        if not submitted:
                            if prepared:
                                db.execute('DELETE FROM request_resumes WHERE parent=?',(parent,))
                            return failure('INVALID_GROUP_REQUEST',
                                           'Only the linked account was supplied. No group change was dispatched.',
                                           dispatched=False, automatic_retry=False,
                                           next_step='Ask for at least one other verified participant. Do not retry.')
                    if not set(numbers).issubset(submitted):
                        raise ValueError
                    reviewed, _ = explicit_numbers('\n'.join('+'+phone.split('@')[0] for phone in submitted),owner,False)
                    if list(reviewed) != submitted:
                        raise ValueError
                    numbers = dict.fromkeys(submitted)
                else:
                    extra, skipped = explicit_numbers(source['roster_text'],owner,False)
                    excluded += skipped + len(set(numbers).intersection(extra))
                    numbers.update(extra)
            elif adding:
                numbers, excluded = explicit_numbers(source['addition_body'],owner,bool(contacts or final))
            else:
                numbers, excluded = parse(text,args['name'],owner,with_contacts=bool(contacts or final))
        except ValueError:
            return failure('INVALID_GROUP_REQUEST',help_text,**(prepared or {}))
        participants = set(numbers)
        if resolving:
            submitted = list(numbers)
        elif not final and (len(submitted) != len(participants) or set(submitted) != participants):
            return failure('GROUP_ROSTER_MISMATCH','The reviewed phone list differs from the owner message. No group change by this call.',
                           next_step='Check all lines. Ask for a fresh corrected command if unclear. Never guess.')
        identities, proofs, unresolved = set(), {}, []
        directory = source.get('group_matches') or {}
        if final:
            rows = directory.get('review',[])
            if len(rows) != len(submitted):
                return stale(adding)
            expected = json.loads(prior[8])
            for index, fingerprint in expected.items():
                binding, actual = rows[int(index)]
                if actual != fingerprint:
                    return stale(adding)
                identities.update(binding)
            excluded = prior[9]
        if contacts:
            matches = directory.get('matches',[])
            if len(matches) != len(contacts):
                return failure('INVALID_GROUP_REQUEST',help_text)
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
        payload = (dict(chat_jid=target,participants=submitted) if adding
                   else dict(name=args['name'],participants=submitted))

        def readable(binding):
            return all(adapter._readable(db,(ref,gen,adapter.alias(jid)),jid) for jid in binding)

        def check():
            if (not allowed() or (quoted and not can_read_quote()) or revoked_targets(db,ref,gen,'send_message','recipient').intersection(set(submitted) | identities)
                    or not readable(identities)):
                raise ValueError('Current group Write required')
            if draft and review() != prior:
                raise ValueError('Review changed')

        db.execute('BEGIN IMMEDIATE')
        check()
        # A cached receipt is valid only for the same input positions.
        payload_hash = digest([payload,self_position] if self_position else payload)
        row = db.execute('SELECT receipt,alias FROM owner_request_jobs WHERE id=?',(job,)).fetchone()
        if row:
            if recovery:
                return request_resume.unavailable()
            if resolving or not row[0] or row[1]!=payload_hash:
                return uncertain(adding)
            saved = json.loads(row[0])
            return outcome(saved,'error_code' in saved)
        if not getattr(worker,'standing_text_key','') or worker.process.poll() is not None:
            if prepared:
                return failure('GROUP_WORKER_UNAVAILABLE','The linked group worker is unavailable.',**prepared)
            if not recovery and not resolving and not draft and not contacts:
                return request_resume.issue(db,adapter,parent,args,stamp,proof,'GROUP_WORKER_UNAVAILABLE')
            return failure('GROUP_WORKER_UNAVAILABLE','Verify the linked owner and writable account worker.')
        if resolving:
            if prior != review():
                return stale(adding)
            if not draft and prior and prior[0] == job and prior[5] != digest([subject,contacts]):
                return stale(adding)
            blocked = revoked_targets(db,ref,gen,'send_message','recipient')
            pending = [dict(index=i,options=[label for binding,label in directory['options'][i-1]
                        if not blocked.intersection(binding) and readable(binding)]) for i in unresolved]
            # Store only source references and digests, never names or a roster.
            evidence = {i:proofs[jid] for i,jid in enumerate(submitted) if jid in proofs}
            if adding and pending:
                # Recover the exact account-local target after a clarification, without storing contacts.
                evidence = {'alias': args['alias']}
            expires = prior[10] if prior and prior[0]==job else int(time.time())+REVIEW_SECONDS
            db.execute('INSERT OR REPLACE INTO group_reviews VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (gen,origin,job,mid,stamp,original_parent,source_hash,digest([subject,contacts]),
                        None if pending else parent, None if pending else digest([subject,submitted]),
                        json.dumps(evidence),excluded,expires))
            if pending:
                return outcome(dict(**target_fields,state='needs_clarification',draft_id=job,unresolved=pending,
                                    next_step='Ask about all unresolved positions together. Never send a subset.'),False)
            return outcome(dict(**target_fields,state='ready',draft_id=job,
                                participants=['+'+jid.split('@')[0] for jid in submitted],
                                excluded_count=excluded),False)
        # The claim and invalidation must commit together before transport.
        if not recovery:
            db.execute('DELETE FROM request_resumes WHERE parent=?',(parent,))
        # Persist the claim before transport. No raw numbers in the journal.
        db.execute("""INSERT INTO owner_request_jobs VALUES(?,?,?,?,?,?,0,NULL,NULL,'dispatching',NULL,?)""",
                   (job,gen,origin,parent,'',payload_hash,int(time.time())))
        db.commit()
        try:
            db.execute('BEGIN IMMEDIATE')
            check()
            reply = adapter.writer._dispatch(db,operation,payload,native=True,standing=True)
            result = (addition_receipt if adding else receipt)(reply,payload,excluded)
            if self_position and 'error_code' not in result:
                for key in ('added_positions','existing_positions','refused_positions','unknown_positions'):
                    if key in result:
                        result[key] = [i + 1 if i >= self_position else i for i in result[key]]
                result['excluded_positions'] = [self_position]
            if not db.in_transaction:
                db.execute('BEGIN IMMEDIATE')
            if not adding:
                alias = adapter.alias(result['jid'])
                adapter._register(db,adapter._binding(alias),result['jid'],alias)
                result['alias'] = alias
            db.execute("UPDATE owner_request_jobs SET state=?,destination=?,receipt=? WHERE id=?",
                       (result.get('state','rejected'),target or result['jid'],json.dumps(result),job))
            db.commit()
            return outcome(result,'error_code' in result)
        except Exception:
            db.rollback()
            db.execute("UPDATE owner_request_jobs SET state='uncertain' WHERE id=? AND state='dispatching'",(job,))
            return uncertain(adding)
