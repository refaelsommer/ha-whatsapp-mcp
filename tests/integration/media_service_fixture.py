"""Full coordinator fixture for MCP-to-fake-WhatsApp acceptance."""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'candidates'))
from media_config import load_media_config
from media_service import MediaService

# First line is synthetic grant config; EOF later requests a graceful stop.
account=json.loads(sys.stdin.readline())['account']
configuration=load_media_config(sys.argv[1],account)
service=MediaService(sys.argv[1],configuration.grant,configuration.quota,reserve=configuration.reserve)
try:
    service.start()
    assert service.healthy
    print('ready',flush=True)
    sys.stdin.read()
finally:
    if not service.close(timeout=10):
        raise RuntimeError('fixture failed to drain')
