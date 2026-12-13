"""Check shipped localizations, including the polling fragments and initial HTML."""
import ast
from functools import partial
import json
from pathlib import Path
from string import Formatter
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2] / 'whatsapp_mcp'
sys.path.insert(0, str(ROOT))
import dashboard_language
import dashboard_layout
from sync_views import switch_confirmation, cancel_confirmation
from translation import translate, _CATALOGS


class Translation(unittest.TestCase):
    def test_catalogs(self):
        def distinct(pairs):
            self.assertEqual(len(pairs), len(dict(pairs)))
            return dict(pairs)

        def fields(text):
            return sorted(name for _, name, _, _ in Formatter().parse(text) if name is not None)

        en, he = [json.loads((ROOT / 'locales' / f'{locale}.json').read_text(encoding='utf-8'),
                             object_pairs_hook=distinct) for locale in ('en', 'he')]
        self.assertEqual(en.keys(), he.keys())
        for key in en:
            self.assertRegex(key, '^[a-z][a-z0-9_.]+$')
            self.assertTrue(en[key] and he[key])
            self.assertEqual(fields(en[key]), fields(he[key]), key)
            self.assertTrue(all(name.isidentifier() for name in fields(en[key])))

    def test_static_calls(self):
        for path in ROOT.glob('*.py'):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not node.args:
                    continue
                name = getattr(node.func, 'id', getattr(node.func, 'attr', None))
                if name in ('tr', 'translate') and isinstance(node.args[0], ast.Constant):
                    self.assertIn(node.args[0].value, _CATALOGS['en'], (path, node.lineno))

    def test_locale_and_fallback(self):
        request = SimpleNamespace(path='/', headers={'Cookie': 'wa_dashboard_lang=he'})
        self.assertEqual(dashboard_language.language(request), 'he')
        request.path = '/?lang=en'
        self.assertEqual(dashboard_language.language(request), 'en')
        self.assertEqual(translate('dashboard.settings', 'zz'), 'Settings')
        with patch.dict(_CATALOGS, {'he': {}}):
            self.assertEqual(translate('switch.confirm_title', 'he', bot='{name}'), 'Switch to {name}?')

    def test_pages_and_fragments(self):
        for lang, direction in [('en', 'ltr'), ('he', 'rtl')]:
            tr = partial(translate, locale=lang)
            switch = switch_confirmation('grok', tr)
            cancel = cancel_confirmation(dict(sid='abc', source='grok', target='dot'), 'x"><script>', tr)
            self.assertIn(tr('switch.confirm_title', bot='Dot'), switch)
            self.assertIn(tr('switch.cancel_action', bot='GrokBot'), cancel)
            self.assertIn('x&quot;&gt;&lt;script&gt;', cancel)
            body = dashboard_layout.document('Test', '', switch + cancel)
            page, _ = dashboard_layout.render(body, '/settings', {}, lang, tr, True, None)
            self.assertIn(f'lang="{lang}" dir="{direction}"', page)
            self.assertIn(switch + cancel, page)
            with patch.dict(_CATALOGS[lang], {'time.now': '"<test>'}):
                home, _ = dashboard_layout.render(body, '/', {}, lang, tr, True, None)
            self.assertIn('data-now="&quot;&lt;test&gt;"', home)
            self.assertIn(f'data-yesterday="{tr("time.yesterday")}"', home)


if __name__ == '__main__':
    unittest.main()
