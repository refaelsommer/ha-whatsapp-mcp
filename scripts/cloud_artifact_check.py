"""Offline comparison with reviewed immutable artifact records, never deployment.

A match validates only the supplied snapshot against repository evidence. It
cannot attest the installed image, live compatibility, grants or owner approval.
Input is bounded JSON on stdin; arbitrary input values are never echoed.
"""
import json
from pathlib import Path
import sys

CATALOG = Path(__file__).resolve().parents[1]/'docs/reviewed-artifact-bundles.json'
COMPONENTS = ('person-a', 'person-b', 'gateway')


def unique_pairs(pairs):
    result = {}
    for key,value in pairs:
        if key in result: raise ValueError('duplicate key')
        result[key]=value
    return result


def review(snapshot):
    if type(snapshot) is not dict or set(snapshot) != {'platform','components'}:
        raise ValueError('invalid artifact snapshot')
    platform=snapshot['platform']
    components=snapshot['components']
    if platform not in ('arm64','amd64') or type(components) is not dict or set(components)!=set(COMPONENTS):
        raise ValueError('invalid artifact snapshot')
    catalog=json.loads(CATALOG.read_text(),object_pairs_hook=unique_pairs)
    if catalog['version']!=1: raise ValueError('unsupported artifact catalog')
    matches={}
    for name in COMPONENTS:
        supplied=components[name]
        if type(supplied) is not dict or set(supplied)!={'version','revision','manifest_digest'} or any(type(v) is not str for v in supplied.values()):
            raise ValueError('invalid component snapshot')
        matches[name]=set()
        for bundle in catalog['bundles']:
            artifact=bundle['components'][name]
            expected=dict(version=artifact['version'],revision=artifact['revision'],manifest_digest=artifact['platforms'][platform])
            if supplied==expected: matches[name].add(bundle['id'])
    common=set.intersection(*(matches[name] for name in COMPONENTS))
    if len(common)==1:
        state='matches_reviewed_bundle'
        action='Verify installed provenance, approved policy/catalog and runtime acceptance before any cutover.'
    elif all(matches.values()):
        state='mixed_reviewed_bundles'
        action='Treat this as partial maintenance. Preserve jobs and account data; complete or roll back only the approved upgrade plan.'
    else:
        state='unrecognized_artifacts'
        action='Inspect private installed-image provenance against the reviewed release record; do not substitute tags or recreate tunnels.'
    return dict(result=state,bundle=next(iter(common)) if len(common)==1 else None,
                checks=[dict(component=name,result='recognized' if matches[name] else 'unrecognized') for name in COMPONENTS],
                installed_image_verified=False,runtime_compatibility_verified=False,
                authorization_verified=False,rollout_approved=False,action=action)


def main():
    try:
        raw=sys.stdin.buffer.read(65537)
        if len(raw)>65536: raise ValueError('oversized snapshot')
        report=review(json.loads(raw.decode('utf-8'),object_pairs_hook=unique_pairs))
    except (ValueError,TypeError,KeyError,OSError,RecursionError):
        print('{"result":"invalid_snapshot_or_catalog","installed_image_verified":false}')
        return 2
    print(json.dumps(report,sort_keys=True))
    return 0 if report['result']=='matches_reviewed_bundle' else 2


if __name__=='__main__':raise SystemExit(main())
