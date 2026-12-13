"""Local plain-text translations. Escape at the output boundary (HTML, attributes, etc.)."""
import json
from pathlib import Path


def _catalog(locale):
    path = Path(__file__).with_name('locales') / f'{locale}.json'
    return json.loads(path.read_text(encoding='utf-8'))


_EN = _catalog('en')
_CATALOGS = {'en': _EN, 'he': _catalog('he')}
# Workers and persisted status records predate keyed dashboard labels.
_STATUS_KEYS = {value: key for key, value in _EN.items() if key.startswith('dashboard.')}


def translate(key, locale='en', **params):
    key = _STATUS_KEYS.get(key, key)
    template = _CATALOGS.get(locale, _EN).get(key, _EN.get(key, key))
    return template.format(**params) if params else template
