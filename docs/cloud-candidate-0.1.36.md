# Candidate bundle: accounts 0.1.36 and gateway 0.0.14

Status: **published and independently registry-verified; not installed or approved
for live access**. Publication run `47516765091` passed all six platform builds
and three manifest jobs. Anonymous manifest/config/layer hash, size and provenance
verification passed for all three components and both architectures. Reports:
`/tmp/wa-candidate-036-accounts-verified.json` and
`/tmp/wa-candidate-014-gateway-verified.json`. Only public digests were saved.
Stable HA manifests remain accounts 0.1.30 / gateway 0.0.8. The previous published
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
  of this frozen source. Its initial native run `47516671579` failed on a fixture name assertion.
  Pinned SecureTar reproduced that naming difference locally; correction
  `82c84c5` passed both native architectures in `47516950742`; the restore
  and source/archive/acquisition markers were confirmed in both logs. This is
  synthetic fixture evidence, not production HA restoration.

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

## Verified immutable digests

### person-a

- Index: `sha256:ae610c3aa5b4892797e64c536cea96b613903b7fe13bb1a4258819686319f787`
- arm64 manifest: `sha256:9d160b54ce044e961edbf9ed10287012709dd326bc981014912375f11da61604`
- arm64 config: `sha256:06c0b694a35be9d64cf28a7a8ee1383035182321cc903ccdf7f3bfec9bb3aac6`
- amd64 manifest: `sha256:c1dbdbf44ec21873eb1b8472ad02c494c5a93be1d8a9a2d4fcbb106895c184e1`
- amd64 config: `sha256:83c198d2a7593f6efc20ff635063bd787a793fe5698d749f60a99c0e8c91bafa`

### person-b

- Index: `sha256:a26753dbe9a02544df7270954cb0b7b03713ff7ccff67dcd2609344fd8403e4a`
- arm64 manifest: `sha256:27378acd924318ecd2c4c775ff7f606a6e1b68959e30abd9b3429dca19a1a7c9`
- arm64 config: `sha256:5ca358a4d065867806192b0e4a2e35684d0164fef0e2d2b68799cf8501faa254`
- amd64 manifest: `sha256:69589030d093086616efb392e7295cde0a3572773c2a151b238f4beb50587513`
- amd64 config: `sha256:293fd499664f66dca6531c00b3129a3aaa1261e449d78f751ac27aed6d9e75e4`

### gateway

- Index: `sha256:ba4cbc53ce4ff03b5c857184d28d5b251870f5b2be2d90a0e9765d4cbb52b5a8`
- arm64 manifest: `sha256:59ebc842f8a2fb7dd42f8dbe42ea13960fd522a641161c2f409ccde65b504e79`
- arm64 config: `sha256:1388822044a70f59fe3723674175ff5cd46c81dfa0015acca0dfdaa677537252`
- amd64 manifest: `sha256:9ccc55ea7b2f5dda481fd628b1a8de2a6c8c82209936d2b5f7937e4350823530`
- amd64 config: `sha256:6d3bd12bc0101259e5a2f395f8d890a2cf02d0b7c70550b8092360d00755f67c`
