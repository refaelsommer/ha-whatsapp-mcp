"""Supervise two isolated tunnel routes; credentials travel through environment."""
import json,os,re,signal,subprocess,sys,time
from urllib.request import urlopen
from pathlib import Path


def settings(options):
    result=[]
    for account in ('a','b'):
        tunnel=options.get('person_'+account+'_tunnel_id','')
        key=options.get('person_'+account+'_runtime_key','')
        if not isinstance(tunnel,str) or not re.fullmatch(r'tunnel_[a-z0-9]{32}',tunnel) or not isinstance(key,str) or not key.strip():
            raise ValueError('Configure the tunnel ID and runtime key for Person '+account.upper())
        result.append((account,tunnel,key))
    if result[0][1]==result[1][1]:raise ValueError('Person A and Person B require different tunnel IDs')
    return result


def wait_for_server(child, timeout=30):
    deadline=time.monotonic()+timeout
    while child.poll() is None and time.monotonic()<deadline:
        try:
            with urlopen('http://127.0.0.1:8090/health',timeout=1) as response:
                if json.load(response)=={'status':'local_server_running'}:return
        except (OSError,ValueError):pass
        time.sleep(0.1)
    raise RuntimeError('Local pilot did not become ready')


def main():
    try:accounts=settings(json.loads(Path('/data/options.json').read_text()))
    except (ValueError,OSError):
        print('Pilot requires separate valid tunnel IDs and runtime keys for both accounts; configure the HA app options.',flush=True)
        return 1
    children=[]
    stopping=False
    signalled=set()
    def stop(*_):
        nonlocal stopping
        stopping=True
        for child in children:
            if id(child) not in signalled and child.poll() is None:
                signalled.add(id(child))
                child.terminate()
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    try:
        children.append(subprocess.Popen([sys.executable,'/app/pilot.py']))
        wait_for_server(children[0])
        for account,tunnel,key in accounts:
            if stopping:return 0
            env=dict(os.environ,CONTROL_PLANE_API_KEY=key)
            children.append(subprocess.Popen(['/usr/local/bin/tunnel-client','run',
                '--control-plane.tunnel-id',tunnel,'--mcp.server-url','http://127.0.0.1:8090/person-'+account+'/mcp',
                '--mcp.oauth-discovery=disabled','--control-plane.poll-channel=main',
                '--health.listen-addr','127.0.0.1:0'],env=env))
        while all(child.poll() is None for child in children):time.sleep(1)
        return 1
    except RuntimeError:
        print('Local pilot did not become ready; tunnel clients were not started.',flush=True)
        return 1
    finally:
        stop()
        for child in children:
            try:child.wait(timeout=35 if child is children[0] else 10)
            except subprocess.TimeoutExpired:child.kill();child.wait()

if __name__=='__main__':sys.exit(main())
