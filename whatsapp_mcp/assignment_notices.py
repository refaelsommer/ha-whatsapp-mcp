"""Deliver a revision notice to the responder's configured wake transport."""
import responder
import slack_signal


def publish(bot, revision, assignment, profiles, webhook):
    if bot == 'grok':
        if not webhook or not webhook[0]:
            return False
        responder.post_webhook(*webhook, dict(kind='automation_assignments_changed', revision=revision,
                                              direct_replies=assignment))
    else:
        signal = next((p['signal'] for p in profiles.values() if p.get('signal',{}).get('webhook')
                       or p.get('signal',{}).get('bot_token')), None)
        if not signal:
            return False
        slack_signal.post_signal(signal.get('webhook',''), 'DOT-HA-ASSIGNMENTS', signal.get('bot_token',''),
                                signal.get('channel',''), assignment_revision=revision)
    return True
