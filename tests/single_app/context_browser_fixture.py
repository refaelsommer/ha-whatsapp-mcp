"""Offline settings page with synthetic context statistics."""
from pathlib import Path
from types import SimpleNamespace
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from dashboard import THEME
import dashboard_layout
from dashboard_controls import page_heading
import dashboard_snapshots as ui
from responder_settings_views import responder_panel
from sync_views import health_panel
from translation import translate


def fixture(lang):
    def tr(key, **params):
        return translate(key, lang, **params)

    status = SimpleNamespace(mode='grok', configured=True, accepted='verified', review_stamp='test')
    slot = ('grok', 598016, 1797376770, 5)
    entries = [dict(source='grok',bytes=slot[1],updated=slot[2],sid='a'*64,policy='ok',safety=False)]
    entries.insert(0, dict(entries[0], sid='b'*64, safety=True, updated=slot[2]+24, bytes=614400))
    entries.append(dict(entries[1], sid='c'*64, policy=None, updated=slot[2]-3600))
    controls = ui.render(entries, 5, 'test', tr) + ui.alert_controls(
        SimpleNamespace(form_token='test',context_alerts=SimpleNamespace(enabled=True)),tr)
    review = ui.preview_dialog(dict(source='grok',bytes=slot[1],updated=slot[2],review='test',
        current_messages=1248,snapshot_messages=1112,current_chats=24,snapshot_chats=21,
        added=1,removed=137),'test','choice',tr)
    body = responder_panel(status, None, 'test', tr, None, None, True, True, {}, slot, 24, True, snapshots=controls)
    doc = dashboard_layout.document('Settings', THEME, page_heading(tr("dashboard.settings"), show_version=True) + body, 'chat-permissions')
    page = dashboard_layout.render(doc, '/settings', {}, lang, tr, True, 'test')[0]
    report = dict(state='ok', bytes=638976, chats=24, users=658, replies=590, messages=1248,
                  recent=73, latest=1797386723, checked=1797386770, elapsed_ms=3.85, bot='grok')
    return dict(page=page, review=review, saved=ui.render(entries, 4, "test", tr, notice="saved"), ok=health_panel(report, slot, 24, tr),
                invalid=health_panel(dict(state='invalid'), slot, 24, tr))


print(json.dumps({lang: fixture(lang) for lang in ('en','he')}))
