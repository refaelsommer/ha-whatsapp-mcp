# Verified operator code artifacts

These are **uninstalled code artifacts**, not an executable rollout, credentials,
HA configuration or a live-access grant. They are separate from the account and
gateway container images. Final trusted preflight and execution activation remain
unfinished; all historical live pilot approvals are expired.

## New prepared candidate — native implementation checks passed

Source `559072da08b964dea14434ecc82e8e66321bcd41` includes private maintenance
records, pinned HA entry selection, the stdin preparation command and grouped
operator standby provisioning. It is **not installed or approved for execution**.
Native run `47528890532` tests the same implementation at `07741c0` (the following
commit only updates tracking documentation); both architectures passed. The preceding
grouped-provider run `47528777042` passed both architectures, including the actual
offline TLS provisioning test. Both logs for `47528890532` confirm that the actual
HA entry manager rejects invalid maintenance selection without provider calls or
fallback. A later additional composed-TLS test at `b12452d` is still running;
it changes tests only and is not needed to reproduce these package bytes.

| Artifact | Bytes | Manifested files | SHA-256 |
| --- | ---: | ---: | --- |
| Operator library ZIP | 211369 | 90 | `92b720a9916aeeaec9d39eb452331e9411d31d9862df4f938d1bc801a5c7166a` |
| HA integration ZIP | 240209 | 101 | `18187ec4f0210759e28a6fa2bf89ca7a3af6f0cc0386be87c67698186d8323e2` |

Prepared at `/tmp/wa-cloud-operator-559072d.zip` and
`/tmp/wa-cloud-integration-559072d.zip`; temporary files are not durable hosting.
Both rebuilt byte-for-byte locally, all manifested hashes matched, and the
integration passed the installer's bounded archive verification without extraction.
These checks establish package integrity, not runtime acceptance. No private
configuration was read or packaged. Rebuild instructions below also apply to this
source, using its own hashes and fresh paths; do not mix versions.

## Earlier verified frozen source

Source: `b776a767711895dd7ae360785b4b413e56b1dbd0`.

- Full local regression: 1,150 tests, 1,069 passes, 81 platform skips, exit zero.
- Native HA run `47518695854`: both ARM64 and AMD64 passed, including root-private
  saved device configuration, pinned reload, actual HA initializer propagation,
  rejection of competing identity inputs, and packaged integration lifecycle.
- The preceding device startup/reload run `47518408244` also passed both
  architectures. These are synthetic/native fixtures, not live HA acceptance.

## Prepared files

| Artifact | Bytes | Manifested files | SHA-256 |
| --- | ---: | ---: | --- |
| Operator library ZIP | 194677 | 86 | `b13d764ecb71257f5a1fe3209ab53fa4a5ec75e308250eb1f50182c06b6b5163` |
| HA integration ZIP | 222318 | 97 | `ca5ce7dae2df08b6494eee3e0211a34f7862245ce39dc10015f08aab22fadbc0` |

Prepared local paths were `/tmp/wa-cloud-operator-b776a76.zip` and
`/tmp/wa-cloud-integration-b776a76.zip`. Temporary files are not durable release
hosting. Rebuild from the frozen source if unavailable; never assume a local
file still exists or has the recorded hash.

Both ZIPs were rebuilt byte-for-byte on the preparation host, and every manifested
file hash was checked. The integration ZIP also passed the installer's complete
bounded archive/path/mode/manifest verification without extraction or installation.
Manifest authority flags remain false. The bundles contain code and the public
reviewed image catalog; no live credential or private account configuration was
read or packaged.

## Rebuild and review

From a clean checkout of the full source SHA above, use new output paths:

```sh
python3 scripts/build_cloud_operator.py --output /private/new-operator.zip
python3 scripts/build_cloud_integration.py --output /private/new-integration.zip
```

These commands refuse existing output files. Compression/library differences
across build environments may change ZIP bytes; a different archive hash requires
fresh file-manifest/build review and a new approved pin, not bypassing the
installer's exact-hash check. Do not substitute a later source build under these
hashes. The native runs build and test their own artifacts; the table identifies
the specific locally prepared ZIPs.

The integration installer consumes the **integration ZIP**, not the bare operator
library ZIP. Follow [the setup instructions](unified-cloud-setup.md) only during
an approved installation. Code installation, private provisioning, entry loading,
maintenance consent and WhatsApp scope activation are distinct steps. None was
performed for these artifacts. Preserve the existing integrations and tunnel
identities, and complete [the remaining acceptance](cloud-remaining-acceptance.md).
