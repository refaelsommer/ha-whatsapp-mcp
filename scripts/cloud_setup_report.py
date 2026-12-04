"""One offline setup report for Person A, Person B and the cloud gateway.

Accept private configuration and observed artifact snapshots on stdin. No network,
installation, permission change or credential output. Reports are observations
about supplied snapshots, never proof of live readiness or authorization.
"""
import argparse
import json
import sys

from cloud_readiness import review as review_configuration, unique_pairs
from cloud_artifact_check import review as review_artifacts
from cloud_setup_html import render_html


def review(snapshot):
    if type(snapshot) is not dict or set(snapshot) != {'configuration', 'artifacts'}:
        raise ValueError('invalid setup snapshot')
    configuration = review_configuration(snapshot['configuration'])
    artifacts = review_artifacts(snapshot['artifacts'])
    passed = (configuration['result'] == 'static_checks_pass'
              and artifacts['result'] == 'matches_reviewed_bundle')
    return dict(result='snapshot_checks_pass' if passed else 'needs_attention',
                configuration=configuration, artifacts=artifacts,
                live_access_verified=False, rollout_approved=False,
                remaining_steps=[
                    'Verify actual installed images and HTTPS account identity.',
                    'Validate each approved policy against the exact build, catalog and expiry.',
                    'Review each account source and recipient permissions separately.',
                    'Obtain approval before installation, restart or live scope changes.',
                    'Run independent cloud acceptance for Person A and Person B.',
                ])


def render_text(report):
    lines = ['WhatsApp cloud setup — Person A and Person B', '',
             'Snapshot checks: ' + ('pass' if report['result'] == 'snapshot_checks_pass' else 'needs attention'),
             'No installation, live access or approval is established by this report.', '']
    for component, label in (('person-a', 'Person A'), ('person-b', 'Person B'), ('gateway', 'Gateway')):
        rows = [r for r in report['configuration']['checks'] if r['component'] == component]
        passed = sum(r['result'] == 'pass' for r in rows)
        artifact = next(r for r in report['artifacts']['checks'] if r['component'] == component)
        lines += [f'{label}: {passed}/{len(rows)} configuration checks pass; artifact {artifact["result"]}.']
        for row in rows:
            if row['result'] != 'pass':
                lines.append('  - ' + row['check'].replace('_', ' ') + ': ' + row['action'])
        lines.append('')
    lines += ['Bundle: ' + report['artifacts']['result'].replace('_', ' '),
              report['artifacts']['action'], '', 'Remaining verified steps:']
    lines += ['  - ' + step for step in report['remaining_steps']]
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    format_group = parser.add_mutually_exclusive_group()
    format_group.add_argument('--json', action='store_true', help='Emit the combined machine-readable report')
    format_group.add_argument('--html', action='store_true', help='Emit one offline HTML setup page')
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(2_100_001)
        if len(raw) > 2_100_000:
            raise ValueError('oversized snapshot')
        report = review(json.loads(raw, object_pairs_hook=unique_pairs))
    except (ValueError, TypeError, KeyError, OSError, RecursionError, StopIteration):
        if args.json:
            print('{"result":"invalid_snapshot_or_catalog","live_access_verified":false,"rollout_approved":false}')
        else:
            print('Setup report unavailable: invalid snapshot or artifact catalog. No changes were made.')
        return 2
    print(json.dumps(report, sort_keys=True) if args.json else render_html(report) if args.html else render_text(report))
    return 0 if report['result'] == 'snapshot_checks_pass' else 2


if __name__ == '__main__':
    raise SystemExit(main())
