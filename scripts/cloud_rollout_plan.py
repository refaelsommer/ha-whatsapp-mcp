"""Prepare, never execute, a reviewed three-component HA rollout.

Supervisor installs/updates the store's latest version; a version URL suffix is
not a pin. Observations supplied here must be refreshed at execution time.
No credentials, app options, endpoints or live authorization are accepted.
"""
import argparse
import json
import sys

from cloud_artifact_check import CATALOG, COMPONENTS, unique_pairs


def plan(snapshot):
    if type(snapshot) is not dict or set(snapshot) != {'target_bundle', 'components'}:
        raise ValueError('invalid rollout snapshot')
    if type(snapshot['target_bundle']) is not str or type(snapshot['components']) is not dict or set(snapshot['components']) != set(COMPONENTS):
        raise ValueError('invalid rollout snapshot')
    catalog = json.loads(CATALOG.read_text(), object_pairs_hook=unique_pairs)
    if catalog['version'] != 1:
        raise ValueError('invalid catalog')
    matches = [b for b in catalog['bundles'] if b['id'] == snapshot['target_bundle']]
    if len(matches) != 1:
        raise ValueError('unreviewed target')
    target = matches[0]
    steps, issues = [], []
    for name in COMPONENTS:
        observed = snapshot['components'][name]
        if type(observed) is not dict or set(observed) != {'installed_version', 'store_version', 'available'}:
            raise ValueError('invalid component observation')
        installed, offered = observed['installed_version'], observed['store_version']
        if (installed is not None and type(installed) is not str) or type(offered) is not str or type(observed['available']) is not bool:
            raise ValueError('invalid component observation')
        expected = target['components'][name]
        known = {bundle['components'][name]['version'] for bundle in catalog['bundles']}
        # An unknown current version may be newer, locally modified, or installed
        # from another source. Never turn that uncertainty into a downgrade.
        if installed is not None and installed not in known:
            issues.append(dict(component=name, reason='unreviewed_installed_version'))
        if installed == expected['version']:
            action = 'verify_existing'
        else:
            action = 'install' if installed is None else 'update'
            if not observed['available']:
                issues.append(dict(component=name, reason='store_reports_unavailable'))
            if offered != expected['version']:
                issues.append(dict(component=name, reason='store_offer_does_not_match_target'))
            if installed is not None:
                # Catalog order records historical bundles; do not assume semver
                # or presence of a tag means Supervisor supports downgrading.
                previous = next(i for i,b in enumerate(catalog['bundles']) if b['components'][name]['version'] == installed) if installed in known else None
                selected = catalog['bundles'].index(target)
                if previous is not None and previous > selected:
                    issues.append(dict(component=name, reason='downgrade_requires_separate_recovery_plan'))
        steps.append(dict(component=name, proposed_action=action, target_version=expected['version'],
                          target_revision=expected['revision'], target_platforms=expected['platforms'],
                          after='verify installed artifact and account health before continuing'))
    return dict(result='needs_attention' if issues else 'plan_prepared',
                target_bundle=target['id'], issues=issues,
                # All-or-nothing preparation: never offer a partial executable
                # sequence when any component cannot safely reach the target.
                steps=[] if issues else steps,
                execution_authorized=False, installed_images_verified=False,
                live_scope_authorized=False,
                preconditions=[
                    'Obtain explicit approval for this exact bundle and maintenance window.',
                    'Verify app-to-account bindings and preserve each account options, data and tunnels.',
                    'Reconcile in-flight jobs and confirm a usable recovery point before changes.',
                    'Refresh each store offer immediately before its approved operation.',
                ],
                failure_action='Stop and inspect the same operation/job; do not blindly retry, downgrade, restore or uninstall.',
                completion='Independent Dot and HA acceptance remain required; image installation alone is not completion.')


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    try:
        raw = sys.stdin.buffer.read(65537)
        if len(raw) > 65536:
            raise ValueError('oversized snapshot')
        report = plan(json.loads(raw, object_pairs_hook=unique_pairs))
    except (ValueError, TypeError, KeyError, OSError, RecursionError):
        print('{"result":"invalid_snapshot_or_catalog","execution_authorized":false}')
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0 if report['result'] == 'plan_prepared' else 2


if __name__ == '__main__':
    raise SystemExit(main())
