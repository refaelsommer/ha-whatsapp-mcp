from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
import verify_release_images as verifier


class Response(io.BytesIO):
    status = 200
    def __init__(self, data, digest=None):
        super().__init__(data)
        self.headers = {} if digest is None else {'Docker-Content-Digest':digest}


def encode(value):
    return json.dumps(value, sort_keys=True).encode()


def digest(data):
    return 'sha256:'+hashlib.sha256(data).hexdigest()


class RegistryVerificationTests(unittest.TestCase):
    def fixture(self, *, bad_header=False, bad_size=False, bad_layer=False, bad_revision=False, missing_arch=False):
        objects = {}
        layer = b'harmless image layer'
        layer_digest = digest(layer)
        objects['blobs/'+layer_digest] = b'corrupt' if bad_layer else layer
        children = []
        for arch in ('arm64', 'amd64'):
            config = encode(dict(architecture=arch, config=dict(Labels={
                'org.opencontainers.image.revision': 'b'*40 if bad_revision else 'a'*40,
                'org.opencontainers.image.version':'0.9.1',
                'org.opencontainers.image.whatsapp-reactions':'true'})))
            objects['blobs/'+digest(config)] = config
            manifest = encode(dict(config=dict(digest=digest(config), size=len(config)),
                layers=[dict(digest=layer_digest, size=len(layer)+(1 if bad_size and arch=='amd64' else 0))]))
            objects['manifests/'+digest(manifest)] = manifest
            children.append(dict(digest=digest(manifest), size=len(manifest), platform=dict(os='linux', architecture=arch)))
        index = encode(dict(manifests=children[:1] if missing_arch else children))
        objects['manifests/0.9.1'] = index
        calls = []
        def opener(request, timeout):
            url = request if isinstance(request, str) else request.full_url
            if '/token?' in url: return Response(encode({'token':'fixture-private-token'}))
            path = url.split('/ha-whatsapp-mcp-refael/',1)[1]
            method = request.get_method()
            calls.append((method,path))
            if method=='HEAD': return Response(b'')
            return Response(objects[path], 'sha256:'+'0'*64 if bad_header else digest(objects[path]))
        return opener, calls, index, children

    def run_fixture(self, report, **changes):
        opener, calls, index, children = self.fixture(**changes)
        args = ['verify_release_images.py','0.9.1','--revision','a'*40,
                '--components','person-a','--reactions','true','--report-json',str(report)]
        output = io.StringIO()
        with patch.object(verifier,'urlopen',opener), patch.object(sys,'argv',args), redirect_stdout(output):
            verifier.main()
        return calls, index, children, output.getvalue()

    def test_success_records_only_verified_public_digests(self):
        with tempfile.TemporaryDirectory() as root:
            report = Path(root)/'result.json'
            calls,index,children,output = self.run_fixture(report)
            result = json.loads(report.read_text())['components']['person-a']
            self.assertEqual(result['index_digest'], digest(index))
            self.assertEqual(result['platforms'], {v['platform']['architecture']:v['digest'] for v in children})
            expected={}
            for arch in ('arm64','amd64'):
                raw=encode(dict(architecture=arch,config=dict(Labels={
                    'org.opencontainers.image.revision':'a'*40,
                    'org.opencontainers.image.version':'0.9.1',
                    'org.opencontainers.image.whatsapp-reactions':'true'})))
                expected[arch]=digest(raw)
            self.assertEqual(result['config_digests'],expected)
            self.assertEqual(len([call for call in calls if call[0]=='HEAD']), 1)
            self.assertNotIn('fixture-private-token', output+report.read_text())
            self.assertEqual(list(Path(root).iterdir()), [report])

    def test_mismatched_index_header_prevents_report(self):
        with tempfile.TemporaryDirectory() as root:
            report = Path(root)/'result.json'
            with self.assertRaisesRegex(RuntimeError,'index response digest'): self.run_fixture(report,bad_header=True)
            self.assertFalse(report.exists())

    def test_shared_layer_must_have_same_declared_size(self):
        with tempfile.TemporaryDirectory() as root:
            report = Path(root)/'result.json'
            with self.assertRaisesRegex(RuntimeError,'Repeated layer size'): self.run_fixture(report,bad_size=True)
            self.assertFalse(report.exists())

    def test_corruption_provenance_and_incomplete_platforms_prevent_report(self):
        for change in ('bad_layer','bad_revision','missing_arch'):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as root:
                report = Path(root)/'result.json'
                with self.assertRaises(RuntimeError): self.run_fixture(report,**{change:True})
                self.assertFalse(report.exists())
