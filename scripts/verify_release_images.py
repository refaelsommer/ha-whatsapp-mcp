"""Verify public component manifests, provenance labels and streamed payload hashes.

Uses only anonymous GHCR pull tokens. No image payloads are saved to disk.
Run after the release/candidate image workflow, before changing HA version manifests.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.request import Request, urlopen

ACCEPT=', '.join(('application/vnd.oci.image.index.v1+json',
    'application/vnd.docker.distribution.manifest.list.v2+json',
    'application/vnd.oci.image.manifest.v1+json',
    'application/vnd.docker.distribution.manifest.v2+json'))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version')
    parser.add_argument('--revision',required=True,help='Expected full Git commit SHA')
    parser.add_argument('--reactions',choices=('true','false'),help='Required candidate feature-profile label; omit only for older images')
    parser.add_argument('--components',nargs='+',choices=('person-a','person-b','gateway'),
        default=['person-a','person-b'],help='Components sharing the supplied version')
    parser.add_argument('--report-json',help='Write public verified digests only after every requested component passes')
    args=parser.parse_args()
    if not re.fullmatch(r'\d+\.\d+\.\d+',args.version) or not re.fullmatch(r'[a-f0-9]{40}',args.revision):
        parser.error('Invalid version or revision')
    seen={}
    records={}
    for component in args.components:
        account={'person-a':'refael','person-b':'ortal','gateway':'gateway'}[component]
        repo='refaelsommer/ha-whatsapp-mcp-'+account
        with urlopen('https://ghcr.io/token?service=ghcr.io&scope=repository:'+repo+':pull',timeout=30) as response:
            token=json.load(response)['token']
        def request(path,method='GET'):
            return urlopen(Request('https://ghcr.io/v2/'+repo+'/'+path,
                headers={'Authorization':'Bearer '+token,'Accept':ACCEPT},method=method),timeout=60)
        def document(path,digest=None,size=None,*,index=False):
            with request(path) as response:
                data=response.read(4*1024*1024+1)
                header=response.headers.get('Docker-Content-Digest')
            if len(data)>4*1024*1024:raise RuntimeError('Oversized registry document')
            actual='sha256:'+hashlib.sha256(data).hexdigest()
            if index and header!=actual:
                raise RuntimeError('Registry index response digest mismatch')
            if digest and actual!=digest:
                raise RuntimeError('Registry document digest mismatch')
            if size is not None and len(data)!=size:raise RuntimeError('Registry document size mismatch')
            return (json.loads(data),actual) if index else json.loads(data)
        index,index_digest=document('manifests/'+args.version,index=True)
        records[component]=dict(version=args.version,revision=args.revision,index_digest=index_digest,platforms={},config_digests={})
        architectures=set()
        for child in index['manifests']:
            platform=child['platform'];arch=platform['architecture']
            if platform['os']!='linux' or arch not in ('arm64','amd64') or arch in architectures:
                raise RuntimeError('Unexpected/duplicate release platform')
            architectures.add(arch)
            manifest=document('manifests/'+child['digest'],child['digest'],child['size'])
            config_ref=manifest['config']
            config=document('blobs/'+config_ref['digest'],config_ref['digest'],config_ref['size'])
            labels=config['config']['Labels']
            if args.reactions is not None and labels.get('org.opencontainers.image.whatsapp-reactions') != args.reactions:
                raise RuntimeError('Image reaction feature profile mismatch')
            if (labels.get('org.opencontainers.image.revision')!=args.revision
                    or labels.get('org.opencontainers.image.version')!=args.version
                    or config.get('architecture')!=arch):
                raise RuntimeError('Image provenance/platform mismatch')
            for blob in manifest['layers']:
                digest=blob['digest']
                if digest in seen:
                    if seen[digest]!=blob['size']:
                        raise RuntimeError('Repeated layer size mismatch')
                    with request('blobs/'+digest,'HEAD') as response:
                        if response.status!=200:raise RuntimeError('Layer unavailable anonymously')
                    continue
                sha=hashlib.sha256();total=0
                with request('blobs/'+digest) as response:
                    while True:
                        chunk=response.read(1024*1024)
                        if not chunk:break
                        sha.update(chunk);total+=len(chunk)
                if 'sha256:'+sha.hexdigest()!=digest or total!=blob['size']:
                    raise RuntimeError('Layer size/hash mismatch')
                seen[digest]=total
            records[component]['platforms'][arch]=child['digest']
            records[component]['config_digests'][arch]=config_ref['digest']
            print({'person-a':'Person A','person-b':'Person B','gateway':'Gateway'}[component],arch,
                  'anonymous manifest/config/layer integrity and provenance PASS',flush=True)
        if architectures!={'arm64','amd64'}:raise RuntimeError('Incomplete platform manifest')
    if args.report_json:
        Path(args.report_json).write_text(json.dumps(dict(components=records),indent=2,sort_keys=True)+'\n')
    print('Release verified; no credentials or image payload files were persisted.',flush=True)


if __name__=='__main__':main()
