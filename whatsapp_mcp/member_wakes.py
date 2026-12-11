"""Deliver opaque member events only to separately provisioned member routines."""
from contextlib import closing
from http.client import HTTPException
import sqlite3

from assignments import RESPONDER, effective_owner
from invocation_timing import MEMBER_WAKE_POLL_SECONDS, MEMBER_REWAKE_SECONDS
from responder import invocation_payload, post_webhook, validate
from slack_signal import post_signal, valid_webhook


def configure(routes, credentials, personal_webhooks=()):
    if not isinstance(routes,dict) or routes.keys()-credentials.keys():
        raise ValueError('Member wake requires a matching restricted connection')
    result = {}
    for bot,route in routes.items():
        if not isinstance(route,dict) or not isinstance(route.get('url'),str):
            raise ValueError('Invalid member wake route')
        if route['url'].strip() in personal_webhooks:
            raise ValueError('Member routine requires a separate webhook')
        if bot=='dot' and set(route)=={'url'} and valid_webhook(route['url']):
            result[bot] = (route['url'],'')
        elif bot=='grok' and set(route)=={'url','secret'} and isinstance(route['secret'],str):
            url,key = validate('grok',route['url'],route['secret'])
            if key in credentials.values():
                raise ValueError('Member webhook and connector credentials must differ')
            if not url or not key:
                raise ValueError('Missing member webhook')
            result[bot] = (url,key)
        else:
            raise ValueError('Invalid member wake route')
    return result


def start_dashboard_routing(accounts, previous_grant, previous_event):
    """Keep the newly admitted grants' pre-cutover backlog out of the webhook."""
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS member_routing_migrations (name TEXT PRIMARY KEY)')
        if db.execute("INSERT OR IGNORE INTO member_routing_migrations VALUES('dashboard-grants')").rowcount:
            db.execute("""UPDATE member_invocations SET expires=0 WHERE state='pending'
                AND grant_id IS NOT ? AND ref IS NOT ?""",(previous_grant,previous_event))


def next_wake(accounts,routes,shared=None,local_grok=False):
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        default,personal_url = db.execute('SELECT mode,url FROM responder WHERE id=1').fetchone() or ('dot','')
        bot = effective_owner(db,RESPONDER,default)
        shared_delivery = shared is not None and bot in shared
        local = local_grok and bot == "grok"
        if not local and not shared_delivery and (bot not in routes or routes[bot][0]==personal_url):
            return None
        # Slack delivery is configured per account. Limit the FIFO to accounts
        # with a destination so a missing route cannot starve unrelated members.
        account_clause = ''
        route_accounts = ()
        if shared_delivery and bot == 'dot':
            route_accounts = tuple(ref for ref, signal in shared[bot].items()
                                   if signal.get('webhook') or (signal.get('bot_token') and signal.get('channel')))
            if not route_accounts:
                return None
            placeholders = ','.join('?' for _ in route_accounts)
            account_clause = f' AND a.ref IN ({placeholders})'
        event = db.execute("""SELECT i.ref,a.ref FROM member_invocations i
            JOIN invocation_participants p ON p.id=i.grant_id AND p.generation=i.generation
              AND p.chat=i.chat AND p.participant=i.participant
            JOIN invocation_topics t ON t.generation=i.generation AND t.chat=i.chat AND t.revision=i.topic_revision
            LEFT JOIN invocation_member_rules r ON r.grant_id=p.id
            JOIN accounts a ON a.request_key=i.generation WHERE a.ref NOT IN (SELECT ref FROM deleting)
            AND coalesce(r.revision,0)=i.rule_revision AND i.state='pending' AND i.expires>unixepoch()
            AND i.feedback_until<=unixepoch()
            AND (i.next_wake<=unixepoch() OR i.wake_bot<>?)""" + account_clause + ' ORDER BY i.rowid LIMIT 1',
            (bot, *route_accounts)).fetchone()
        if not event:
            return None
        if shared_delivery and not local:
            if bot == 'grok':
                destination = db.execute('SELECT url,secret FROM responder WHERE id=1').fetchone()
            else:
                signal = shared[bot].get(event[1], {})
                destination = (signal.get('webhook',''), signal.get('bot_token',''), signal.get('channel',''))
            if not destination or not (destination[0] or (bot=='dot' and destination[1] and destination[2])):
                return None
        db.execute('UPDATE member_invocations SET next_wake=unixepoch()+?,wake_bot=? WHERE ref=?',
                   (MEMBER_REWAKE_SECONDS, bot, event[0]))
        if local:
            return (event[0],)
        if shared_delivery:
            return bot,event[0],event[1],destination
        return bot,event[0]


def publish(accounts,routes,stop,shared=None,local_grok=None,hosted=None):
    while not stop.is_set():
        try:
            item = next_wake(accounts,routes,shared,local_grok is not None)
            if item and len(item)==1:
                local_grok(item[0])
            elif item and len(item)==4:
                bot,event,account,destination = item
                if bot=='grok':
                    payload = invocation_payload(account,'DOT-WA-MEMBER',event,'member')
                    if hosted:
                        data = hosted.call_tool('member_invocation_rules',{'event_ref':event})['structuredContent']
                        payload.update(data)
                    post_webhook(*destination,payload)
                else:
                    post_signal(destination[0],'DOT-WA-MEMBER',*destination[1:],event_ref=event)
            elif item:
                bot,event = item
                url,key = routes[bot]
                if bot=='grok':
                    post_webhook(url,key,dict(kind='whatsapp_member_invocation',event_ref=event))
                else:
                    post_signal(url,'DOT-WA-MEMBER',event_ref=event)
        except (HTTPException,OSError,RuntimeError,ValueError,KeyError,IndexError,TypeError,sqlite3.Error):
            print('Restricted member wake unavailable',flush=True)
        stop.wait(MEMBER_WAKE_POLL_SECONDS)
