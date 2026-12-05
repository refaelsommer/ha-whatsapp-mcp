"""Build/import actual isolated bundle and exercise lifecycle + encrypted worker."""
import hashlib
import importlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

sys.path[:0]=['/verification/scripts','/verification/tests/fixtures']
from build_cloud_operator import build
from backup_archive_format_check import create, ROLES, PASSWORD


def main():
    with tempfile.TemporaryDirectory(prefix='operator-bundle-') as directory:
        root=Path(directory)
        with zipfile.ZipFile(io.BytesIO(build())) as archive:archive.extractall(root)
        result=subprocess.run([sys.executable,'-B','/verification/tests/fixtures/ha_integration_check.py',str(root)],
            capture_output=True,text=True,timeout=30)
        if result.returncode:
            print(result.stdout);print(result.stderr);raise AssertionError('Packaged lifecycle failed')
        assert 'real Core STOP journal closure PASS' in result.stdout
        assert 'HA config entry: actual runtime_data lifecycle' in result.stdout
        sys.path.insert(0,str(root))
        worker=importlib.import_module('whatsapp_cloud_operator.cloud_backup_worker')
        path=root/'synthetic.tar';create(path,b'synthetic packaged worker\n',protected=True,compressed=True,cipher=3)
        path.chmod(0o600)
        bindings={role:dict(slug=role,version='fixture') for role in ROLES}
        report=worker.verify_backup_in_worker(path,'fixture',bindings,hashlib.sha256(path.read_bytes()).hexdigest(),password=PASSWORD)
        assert report['authenticated_encryption_verified'] and not report['recovery_verified']
        assert all(row['file_bytes']==len(b'synthetic packaged worker\n') for row in report['components'].values())
    assert not root.exists()
    print('Packaged operator: namespaced lifecycle against real Core STOP and isolated encrypted archive worker PASS')


if __name__=='__main__':main()
