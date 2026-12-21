"""Rebuild a temporary pinned upstream source and run synthetic TLS acceptance.

Usage: python3 tests/integration/run_cloud_read.py [--go /path/to/go]
Requires Go capable of the pinned module's toolchain, patch and network access
for checksum-verified public source/dependencies. Never contacts WhatsApp or HA.
"""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
from urllib.request import urlopen


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--go',default='go')
    parser.add_argument('--media-cleanup',action='store_true',help='Also apply the unshipped media cleanup candidate')
    parser.add_argument('--tunnel-binary',help='Optional verified tunnel-client v0.0.22 binary for local direct-transport acceptance')
    parser.add_argument('--test-pattern',help='Run only matching Go tests, with verbose evidence')
    parser.add_argument('--catalog-output',help='Export synthetic full-capability tool schemas; requires --cloud-scope and the inventory test')
    parser.add_argument('--cloud-scope',action='store_true',help='Test the unshipped generic cloud permission middleware')
    parser.add_argument('--reactions',action='store_true',help='Test the unshipped reaction storage candidate')
    parser.add_argument('--media-bridge',action='store_true',help='Test the unshipped account-local media MCP bridge')
    args=parser.parse_args()
    if args.catalog_output and (not args.cloud_scope or args.test_pattern not in (None, 'TestPinnedFullCapabilityInventory')):
        parser.error('--catalog-output requires --cloud-scope and the full suite or exact inventory test')
    repo=Path(__file__).resolve().parents[2]
    patches=['media-stream','activity-events','edit-events','invocation-events',
             'chat-aliases','typing','media-limit-fix','reply-context','large-media-send','cloud-read-identity','cloud-write-preflight']
    with tempfile.TemporaryDirectory(prefix='wa-cloud-read-test-') as directory:
        root=Path(directory)
        with urlopen('https://codeload.github.com/StephanMeijer/whatsapp-mcp/tar.gz/cae6b92eb3d750957beebf4b7d7f64c8033f9097',timeout=30) as response:
            data=response.read(16*1024*1024+1)
        if len(data)>16*1024*1024 or hashlib.sha256(data).hexdigest()!='689a192da5fa4e60dbc0123922178a8368ff727b1ebc2bdce64c467da8617413':
            raise RuntimeError('Pinned source checksum/size mismatch')
        archive=root/'source.tar.gz';archive.write_bytes(data)
        with tarfile.open(archive) as source:
            for entry in source.getmembers():
                target=(root/entry.name).resolve()
                if root.resolve() not in target.parents or not (entry.isfile() or entry.isdir()):
                    raise RuntimeError('Unsafe source archive member')
            source.extractall(root)
        tree=next(path for path in root.iterdir() if path.is_dir())
        import runpy
        timing = runpy.run_path(str(repo/'scripts/prepare_cloud_account_candidate.py'))
        timing['write_invocation_timing'](repo, tree/'internal/store/invocation_timing.go')
        for name in patches:
            a=repo/'whatsapp_mcp_refael'/(name+'.patch')
            b=repo/'whatsapp_mcp_ortal'/(name+'.patch')
            if a.read_bytes()!=b.read_bytes():raise RuntimeError('Account patch parity failed: '+name)
            subprocess.run(['patch','-p1','-i',str(a)],cwd=tree,check=True,stdout=subprocess.DEVNULL)
        if args.media_cleanup or args.cloud_scope:
            subprocess.run(['patch','-p1','-i',str(repo/'candidates/media-download-cleanup.patch')],cwd=tree,check=True,stdout=subprocess.DEVNULL)
        if args.reactions:
            subprocess.run(['patch','-p1','-i',str(repo/'candidates/reactions/store.patch')],cwd=tree,check=True,stdout=subprocess.DEVNULL)
            subprocess.run(['patch','-p1','-i',str(repo/'candidates/reactions/events.patch')],cwd=tree,check=True,stdout=subprocess.DEVNULL)
            for source in (repo/'candidates/reactions').glob('*.go'):
                shutil.copy(source,tree/'internal/store'/source.name)
            for source in (repo/'candidates/reactions/wa').glob('*.go'):
                shutil.copy(source,tree/'internal/wa'/source.name)
            for source in (repo/'candidates/reactions/mcpserver').glob('*.go'):
                shutil.copy(source,tree/'internal/mcpserver'/source.name)
        if args.media_bridge or args.cloud_scope:
            for source in (repo/'candidates/media-bridge').glob('*.go'):
                shutil.copy(source,tree/'internal/mcpserver'/source.name)
        if args.cloud_scope:
            for source in (repo/'candidates/cloud-scope').glob('*.go'):
                shutil.copy(source,tree/'internal/mcpserver'/source.name)
            subprocess.run(['patch','-p1','-i',str(repo/'candidates/cloud-scope/main.patch')],cwd=tree,check=True,stdout=subprocess.DEVNULL)
            if args.reactions:
                subprocess.run(['patch','-p1','-i',str(repo/'candidates/reactions/cloud.patch')],cwd=tree,check=True,stdout=subprocess.DEVNULL)
                for source in (repo/'candidates/reactions/cloud-tests').glob('*.go'):
                    shutil.copy(source,tree/'internal/mcpserver'/source.name)
        for name in ('whole_reply_test.go', 'invocation_names_test.go'):
            shutil.copy(repo/'tests/integration'/name,tree/'internal/wa'/name)
        for name in ('cloud_read_test.go', 'direct_delivery_probe_test.go', 'whole_mcp_reply_test.go'):
            shutil.copy(repo/'tests/integration'/name,tree/'internal/mcpserver'/name)
        subprocess.run([args.go,'test','./internal/mcpserver','./internal/chatalias',
            './internal/store','./internal/wa','./cmd/whatsapp-mcp','-count=1'] +
            (['-run',args.test_pattern,'-v'] if args.test_pattern else []),cwd=tree,
            env=dict(os.environ,CLOUD_READ_TEST_REPO=str(repo),
                     CLOUD_TEST_CATALOG_OUTPUT=str(Path(args.catalog_output).resolve()) if args.catalog_output else '',
                     CLOUD_TEST_TUNNEL_BINARY=str(Path(args.tunnel_binary).resolve()) if args.tunnel_binary else ''),check=True,timeout=600)


if __name__=='__main__':main()
