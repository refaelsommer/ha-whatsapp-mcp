"""Run only in the disposable gateway candidate container as root.

No HA/network/source credentials. Check actual Linux identity and filesystem
access using a temporary synthetic options file, then reap the real panel child.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0,'/app')
from cloud_maintenance_gate import MaintenanceError
from setup_storage import check_private_storage
from setup_supervisor import SetupChild
from setup_view import gateway_page


def main():
    if sys.platform!='linux' or os.geteuid()!=0:
        raise RuntimeError('Disposable Linux root container required')
    with tempfile.TemporaryDirectory(prefix='setup-private-fixture-') as directory:
        root=Path(directory)
        options=root/'options.json'
        options.write_text('{"fixture":"synthetic-not-a-credential"}')
        options.chmod(0o644)
        try:check_private_storage(root)
        except MaintenanceError:pass
        else:raise AssertionError('Public options accepted')
        options.chmod(0o600)
        root.chmod(0o755)
        try:check_private_storage(root)
        except MaintenanceError:pass
        else:raise AssertionError('Public directory accepted')
        root.chmod(0o700)
        check_private_storage(root)
        child=SetupChild(gateway_page({'person-a':'pilot','person-b':'direct'}),
                         host='127.0.0.1',port=0,drop_privileges=True)
        try:
            child.check()
            status=dict(line.split(':',1) for line in
                        Path('/proc',str(child.process.pid),'status').read_text().splitlines())
            assert status['Uid'].split()==['65531']*4
            assert status['Gid'].split()==['65531']*4
            assert not status['Groups'].strip()
            assert int(status['CapEff'].strip(),16)==0
            # Probe under the same unprivileged identity. It has no capabilities
            # or supplementary groups and may neither read nor create files here.
            probe='''import pathlib,sys
root=pathlib.Path(sys.argv[1])
for operation in (lambda:(root/'options.json').read_bytes(),lambda:(root/'new').write_bytes(b'x')):
    try:operation()
    except PermissionError:continue
    raise SystemExit(1)
'''
            result=subprocess.run([sys.executable,'-c',probe,str(root)],user=65531,group=65531,
                extra_groups=(),umask=0o077,close_fds=True,cwd='/',env={},
                stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=5)
            assert result.returncode==0 and not result.stdout and not result.stderr
            assert not (root/'new').exists()
            child.check()
        finally:
            clean=child.stop(timeout=5)
        assert clean
    print('Gateway setup private-storage denial, UID/GID, groups, capabilities and clean shutdown PASS')


if __name__=='__main__':main()
