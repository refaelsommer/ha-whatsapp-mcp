"""Assemble a private immutable candidate from independently approved local pins.

Use the authenticated source tree and an existing host-specific dependency pin
file. No download, model copy, active pointer, credential or auto-discovery.
"""
from hashlib import file_digest, sha256
import json
from pathlib import Path
from shutil import rmtree
import sys

ROOT = Path(__file__).resolve().parents[2]
FILES = ('dot_voice_service.py', 'dot_voice_node.mjs', 'dot_voice_public.mjs',
         'dot_voice_host.mjs', 'dot_voice_bridge.py', 'dot_voice_worker.py',
         'dot_voice_parallel.py', 'dot_voice_authority.mjs', 'dot_voice_courier.mjs',
         'dot_voice_relay.mjs', 'voice_pipeline.py')


def require(ok):
    if not ok:
        raise ValueError('stage refused')


def unique(items):
    data = dict(items)
    require(len(data) == len(items))
    return data


def load(path, pin):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 16384)
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == pin)
    return json.loads(raw, object_pairs_hook=unique)


def verify(path, digest):
    require(path.is_absolute() and path.resolve() == path and path.is_file()
            and not path.stat().st_mode & 0o022)
    with path.open('rb') as stream:
        require(file_digest(stream,'sha256').hexdigest()==digest)


def stage(destination, dependencies, files):
    require(set(files)==set(FILES) and set(dependencies)=={'python','node','ffmpeg','model_dir','model'})
    for key in ('python','node','ffmpeg'):
        spec = dependencies[key]
        require(set(spec)==({'path','sha256'} if key=='ffmpeg' else {'path','version','sha256'}))
        path = Path(spec['path'])
        require(path.is_absolute())
        verify(path.resolve() if key=='python' else path, spec['sha256'])
    model = Path(dependencies['model_dir'])
    require(model.is_absolute() and model.resolve()==model and set(dependencies['model'])==
            {p.name for p in model.iterdir()}=={'model.bin','config.json','vocabulary.txt','tokenizer.json'})
    for name, digest in dependencies['model'].items():
        verify(model/name,digest)
    require(destination.is_absolute() and destination.resolve()==destination
            and not destination.parent.stat().st_mode & 0o077)
    manifest = json.dumps(dict(version=1,files=files,**dependencies),sort_keys=True,separators=(',',':')).encode()
    require(len(manifest)<=16384)
    destination.mkdir(mode=0o700)
    try:
        for name in FILES:
            source = ROOT / ('whatsapp_mcp' if name=='voice_pipeline.py' else 'clients') / name
            data = source.read_bytes()
            require(sha256(data).hexdigest()==files[name])
            target = destination/name
            with target.open('xb') as stream:
                stream.write(data)
            target.chmod(0o400)
            verify(target,files[name])
        config = destination/'manifest.json'
        with config.open('xb') as stream:
            stream.write(manifest)
        config.chmod(0o400)
        pin = sha256(manifest).hexdigest()
        verify(config,pin)
        return pin
    except BaseException:
        rmtree(destination)
        raise


if __name__=='__main__':
    try:
        _, dest, dependency_path, dependency_pin, release_pin = sys.argv
        dependencies = load(Path(dependency_path),dependency_pin)
        files = load(Path(__file__).with_name('service-pins.json'),release_pin)
        print(stage(Path(dest),dependencies,files))
    except Exception:
        sys.exit('stage refused')
