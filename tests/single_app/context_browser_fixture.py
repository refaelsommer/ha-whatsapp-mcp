"""Offline settings page with synthetic context statistics."""
from pathlib import Path
from types import SimpleNamespace
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from dashboard import THEME
import dashboard_layout
from responder_settings_views import responder_panel
from sync_views import health_panel
from translation import translate


def fixture(lang):
    def tr(key, **params):
        return translate(key, lang, **params)

    status = SimpleNamespace(mode='grok', configured=True, accepted='verified', review_stamp='test')
    slot = ('grok', 598016, 1797376770, 5)
    body = responder_panel(status, None, 'test', tr, None, None, True, True, {}, slot, 24, True)
    doc = dashboard_layout.document('Settings', THEME, body, 'chat-permissions')
    page = dashboard_layout.render(doc, '/settings', {}, lang, tr, True, 'test')[0]
    report = dict(state='ok', bytes=638976, chats=24, users=658, replies=590, messages=1248,
                  recent=73, latest=1797386723, checked=1797386770, elapsed_ms=3.85, bot='grok')
    return dict(page=page, ok=health_panel(report, slot, 24, tr),
                invalid=health_panel(dict(state='invalid'), slot, 24, tr))


print(json.dumps({lang: fixture(lang) for lang in ('en','he')}))
