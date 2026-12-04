"""Full coordinator daemon fixture for MCP-to-fake-WhatsApp acceptance."""
import json
from pathlib import Path
import sys
import threading
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'candidates'))
from media_daemon import run

account=json.loads(sys.stdin.readline())['account']
stop=threading.Event()
def on_eof():
    sys.stdin.read()
    stop.set()
threading.Thread(target=on_eof,daemon=True).start()
raise SystemExit(run(sys.argv[1],account,stop,ready=lambda:print('ready',flush=True)))
