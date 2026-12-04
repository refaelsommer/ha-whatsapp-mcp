# Cloud candidate artifacts — publication and verification

Publishing a candidate image is preparation, not permission to install it, expose
tools, change recipients or switch tunnels. HA version/image manifests remain
unchanged until a concrete owner-approved deployment is ready.

`build-cloud-candidates.yml` accepts an exact project source revision and separate
account/gateway versions. It first requires a completed successful native
`test-cloud-pilot.yml` run for that same revision. Builds check out that exact SHA,
assemble the isolated contexts, and publish all three components for native
ARM64 and AMD64 with source/version/provenance labels. Existing version tags and
manifests are refused rather than overwritten. The workflow does not change HA
metadata or call Home Assistant.

The account binaries embed the reviewed project SHA in the cloud approval
boundary. The gateway retains the existing pilot component and adds route
selection; its old pilot MCP serverInfo version may remain 0.0.6 independently
of the candidate image/package version. Direct connections discover the actual
account MCP server's version and tools.

After publication, anonymously verify registry manifests, platform sets, labels
and every unique layer's size/hash without retaining image payload files:

```sh
python3 scripts/verify_release_images.py ACCOUNT_VERSION --revision SOURCE_SHA
python3 scripts/verify_release_images.py GATEWAY_VERSION --revision SOURCE_SHA --components gateway
```

An unavailable/private package is a failed HA pull gate, not permission to bypass
verification or put registry credentials into a Dot prompt. Fix package
availability through the authorized repository/package controls before announcing
the HA update. Preserve the tested prior image references for rollback.

Current status: publication workflow added and YAML/gates checked; no cloud
candidate release version has been published with this workflow yet. Final
native validation of the latest scope fixes is running. Artifact checks and the
filled approval proposal remain pending.
