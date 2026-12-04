"""Cross-language parser verdicts for synthetic fixture input only."""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'candidates'))
from media_admission_config import parse_media_admission_config
from media_ledger import TransferError

results = []
for case in json.load(sys.stdin):
    try:
        config = parse_media_admission_config(case['raw'].encode(), case['account'])
        results.append(config.policy.fingerprint())
    except TransferError:
        results.append('denied')
json.dump(results, sys.stdout)
