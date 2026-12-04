"""Full coordinator fixture for MCP-to-fake-WhatsApp acceptance."""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'candidates'))
from media_controller import MediaGrant
from media_service import MediaService

# First line is synthetic grant config; EOF later requests a graceful stop.
grant=MediaGrant(**json.loads(sys.stdin.readline()))
service=MediaService(sys.argv[1],grant,1000000,reserve=0)
try:
    service.start()
    assert service.healthy
    print('ready',flush=True)
    sys.stdin.read()
finally:
    if not service.close(timeout=10):
        raise RuntimeError('fixture failed to drain')
