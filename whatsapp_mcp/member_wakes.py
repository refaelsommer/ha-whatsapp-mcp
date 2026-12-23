"""Select authorized member invocations and deliver them to the configured responder."""
from contextlib import closing
from http.client import HTTPException
import sqlite3
from typing import NamedTuple

from assignments import RESPONDER, effective_owner
from invocation_timing import MEMBER_WAKE_POLL_SECONDS, MEMBER_REWAKE_SECONDS
from responder import invocation_payload, validate
from responder_transport import post_prepared_webhook, post_webhook
from slack_signal import post_signal, valid_webhook


class CommandWake(NamedTuple):
    bot: str
    event_ref: str


class LocalWake(NamedTuple):
    event_ref: str


class DedicatedWake(NamedTuple):
    bot: str
    event_ref: str


class SharedWake(NamedTuple):
    bot: str
    event_ref: str
    account: str
    destination: tuple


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


def next_wake(accounts,routes,shared=None,local_grok=False,commands=False):
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        default,personal_url = db.execute('SELECT mode,url FROM responder WHERE id=1').fetchone() or ('dot','')
        bot = effective_owner(db,RESPONDER,default)
        if commands:
            from context_repository import awaiting_activation
            if awaiting_activation(db):
                return None
        shared_delivery = shared is not None and bot in shared
        local = local_grok and bot == "grok"
        commands_only = not local and not shared_delivery and (bot not in routes or routes[bot][0]==personal_url)
        if commands_only and not commands:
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
        if commands_only:
            account_clause += " AND i.kind IN ('new','edit') AND i.wake_bot<>?"
            route_accounts = (*route_accounts, bot)
        event = db.execute("""SELECT i.ref,a.ref FROM member_invocations i
            JOIN invocation_participants p ON p.id=i.grant_id AND p.generation=i.generation
              AND p.chat=i.chat AND p.participant=i.participant
            JOIN invocation_topics t ON t.generation=i.generation AND t.chat=i.chat AND t.revision=i.topic_revision
            LEFT JOIN invocation_member_rules r ON r.grant_id=p.id
            JOIN accounts a ON a.request_key=i.generation WHERE a.ref NOT IN (SELECT ref FROM deleting)
            AND coalesce(r.revision,0)=i.rule_revision AND i.state='pending' AND i.expires>unixepoch()
            AND i.feedback_until<=unixepoch() AND i.steer_parent IS NULL
            AND (i.kind<>'new' OR NOT EXISTS (SELECT 1 FROM member_invocations prior
                WHERE prior.generation=i.generation AND prior.chat=i.chat AND prior.participant=i.participant
                AND prior.grant_id=i.grant_id AND prior.topic_revision=i.topic_revision
                AND prior.rule_revision=i.rule_revision AND prior.rowid<i.rowid
                AND prior.kind IN ('new','edit') AND prior.expires>unixepoch() AND prior.state='preparing'))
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
        if commands_only:
            return CommandWake(bot,event[0])
        if local:
            return LocalWake(event[0])
        if shared_delivery:
            return SharedWake(bot, event[0], event[1], destination)
        return DedicatedWake(bot, event[0])


def deliver(wake, routes, local_grok, hosted):
    if isinstance(wake, LocalWake):
        local_grok(wake.event_ref)
    elif isinstance(wake, DedicatedWake):
        url, key = routes[wake.bot]
        if wake.bot == 'grok':
            post_webhook(url, key, dict(kind='whatsapp_member_invocation', event_ref=wake.event_ref))
        else:
            post_signal(url, 'DOT-WA-MEMBER', event_ref=wake.event_ref)
    elif wake.bot == 'dot':
        url, token, channel = wake.destination
        post_signal(url, 'DOT-WA-MEMBER', token, channel, event_ref=wake.event_ref)
    else:
        payload = invocation_payload(wake.account, 'DOT-WA-MEMBER', wake.event_ref, 'member')
        if hosted is None:
            post_webhook(*wake.destination, payload)
        else:
            def prepare():
                return {**payload, **hosted.prepare_wake(wake.event_ref, wake.destination)}
            post_prepared_webhook(*wake.destination, prepare)


def publish(accounts, routes, stop, shared=None, local_grok=None, hosted=None, commands=None):
    while not stop.is_set():
        try:
            wake = next_wake(accounts, routes, shared, local_grok is not None, commands is not None)
            if wake is not None:
                handled = commands and commands.handle(getattr(wake,'bot','grok'),wake.event_ref)
                if not handled and not isinstance(wake,CommandWake):
                    deliver(wake, routes, local_grok, hosted)
        except (HTTPException, OSError, RuntimeError, ValueError, KeyError, IndexError, TypeError, sqlite3.Error):
            print('Restricted member wake unavailable', flush=True)
        stop.wait(MEMBER_WAKE_POLL_SECONDS)
