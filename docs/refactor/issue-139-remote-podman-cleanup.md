# Remote Podman lifecycle cleanup

The selected Mac lifecycle lane exposed a separate cleanup defect after the
native image qualification. `PodmanAgentRuntime.cleanup()` always attempted to
scan the client's `/proc` for local conmon descendants. macOS has no such tree:
the engine and its container processes run in the Linux VM. This supplemental
scan raised after Podman removal and masked the original startup exception.

The repair limits that local process inventory to Linux. Explicit Podman stop
and removal still run on every platform; transport failures remain visible and
an unconfirmed failed removal remains owned. Linux inventory errors still fail
instead of being treated as an empty process list. No network, privilege,
capture, scorer, native invocation or container policy changes are included.

Seven regressions cover remote cleanup and idempotency, stop/removal failures,
preservation of the original startup cause, and unchanged strict Linux process
inventory. Together with the existing workspace and file-capture contracts,
**15 tests passed without failures or skips on Python 3.10 and 3.13**. The
exact preceding runtime fails five of the seven new regressions on the missing
`/proc` boundary; the two Linux cases pass. The first negative launcher failed
before collection because its external script directory did not include the
source package; that preparation failure is retained separately.

The actual workspace test requests a new directory directly below `/`. The
native SDK image deliberately defaults to UID 1000 and cannot satisfy this
fixture requirement. The corrected lifecycle profile uses the already pinned
root-default Ubuntu 22.04 image without overriding a product user or changing
the two test cases. Actual execution of the repaired installed wheel remains a
separate acceptance gate.

The preceding `da4a2b6f81d26ecbea67cfd857f0282a328447f5` wheel has completed
2,298 full installed CPU cases with 76 explicit skips on each Python version,
105 Linux process cases, all 15 rootless native-image cases, nine measurement
cases, one verifier replay and the one-call external adapter profile. Those
receipts retain their original wheel and Core identities. Native invocation
uses its own cleanup path; the generic controller lifecycle repair does not
relabel or repeat those successful model/native results. The first clean-HOME
native attempt ended with an AppleHV VM crash after 13 passes; its two failures
and incomplete finalization remain recorded. The unchanged retry passed all 15
and completed installed/image/SDK identity and owned-container checks.

Task-owned receipts live under `.refactor/evidence/diana-139/`:

- `20261104T161746390753Z-remote-client-cleanup-final313`
- `20261104T161746770854Z-remote-client-cleanup-final310`
- `20261104T161711439308Z-remote-client-cleanup-baseline-negative-v2`
- `native-podman6-installed-independent-review.json`

The successor wheel, updated Hebe provenance pin and final combination still
require their own affected installed checks. This record makes no publication,
server/GPU, arbitrary external-agent or completed issue-139 acceptance claim.
