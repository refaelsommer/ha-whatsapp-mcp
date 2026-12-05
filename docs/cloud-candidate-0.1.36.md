# Candidate bundle: accounts 0.1.36 and gateway 0.0.14

Status: **publication running; not registry-verified, installed or approved for live access**.
Publication run: `47516765091`.
Stable HA manifests remain accounts 0.1.30 / gateway 0.0.8. The last published
bundle is [0.1.35 / 0.0.13](cloud-candidate-0.1.35.md).

## Frozen source and validation

Source: `8e20563efaba2f77f186faee618eeaa1702a69d2`.
Profile: reactions enabled; managed runtime remains opt-in.

- Full local suite: 1,145 tests, 1,065 passed, 80 platform skips, exit zero.
- Native HA run `47515969873` passed both architectures at `b1034ac`.
  Only three documentation files differ between that commit and frozen source;
  runtime, tests and workflow are identical.
- Full candidate run `47516331028` uses this exact frozen source with reactions
  and large-payload checks. All four jobs passed. Full logs were saved to
  `/tmp/wa-candidate-036-native.log`. Synthetic 2 GB checks do not prove cloud
  transfer or physical Pi resource limits.
- Anonymous registry HEAD checks immediately before dispatch confirmed all nine
  proposed tags absent. Publication is bound to the frozen source input even
  though the workflow dispatch head is the later test-only commit `706977a`.
- The later isolated restore fixture in `706977a` is test-only and is not part
  of this frozen source. Its native run is `47516671579`; it is not evidence
  for production HA restoration.

The candidate includes recovery inventory revision 6: persistent locks, explicit
socket rules, group IDs, inventory digest binding, complete regular-file coverage
and exact directory UID/GID/mode snapshots. Source collection and encrypted
archive acquisition must agree on files and directories across the held cycle.
Old or incomplete recovery responses fail closed. The payload auditor now detects
unexpected ledger files and unlinked open payloads instead of excluding the
whole ledger subtree.

None of these checks establishes source authenticity, complete restoration,
physical Pi cleanup or production execution authorization. The operator/setup
integration remains a separate local artifact and is not installed by publishing
runtime images. No new Supervisor, Docker or Core API permissions are introduced.

## Publication gates

1. Confirm all four exact-source validation jobs succeed.
2. Immediately before dispatch, verify all nine destination tags are absent;
   fail on any inconclusive registry result and never overwrite existing tags.
3. Dispatch `build-cloud-candidates.yml` for the frozen source above, accounts
   `0.1.36`, gateway `0.0.14`, `reactions=true`.
4. After all six builds and three manifest publications pass, independently verify
   anonymous index/platform/config/layer hashes and provenance using
   `scripts/verify_release_images.py`. Save public digest reports only.
5. Add verified digests to the reviewed artifact catalog and this note. Keep
   stable HA manifests unchanged; image publication does not activate anything.

Installation and live access require fresh owner approval. Preserve account
identities, tunnels, recipient scopes and existing integrations. Never replay
uncertain writes, discard durable jobs, or reactivate expired grants. Full Dot
tool parity, real cloud media limits, Pi recovery/cleanup and Mac-off invocation
and reply acceptance remain pending for both accounts.
