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

## Stop grace and client command deadline

The first installed successor passed all 15 focused cases on both Python
versions. Its real Ubuntu lifecycle run then reached successful workspace
creation but exposed a separate stop deadline collision: `podman stop -t 30`
received the same 30-second client timeout. A PID 1 that ignored SIGTERM consumed
the full grace, leaving no time for Podman's forced-stop response. The original
failed receipt remains at `remote-cleanup-lifecycle-py313`.

`cleanup_timeout` retains its existing **per-command** ceiling for process-group
termination, stop and removal; it was never a single global cleanup deadline.
The stop grace now reserves up to five seconds inside that ceiling, or half of
a ceiling below ten seconds, and rounds down to a nonnegative integer. Thus the
default is a 25-second grace inside the unchanged 30-second client timeout.
Forced removal still runs, and a real stop transport timeout is still reported
even when removal succeeds. No timeout is extended and no failure is masked.

The expanded focused gate passed **21 cases without failures or skips** on
Python 3.10 and 3.13 (`20261104T163400098042Z` and
`20261104T163359695235Z`). Four default/fractional deadline cases fail against
the preceding runtime; the already-zero small grace and strict timeout-error
case pass. The initial negative harness incorrectly expected five failures;
the preserved run demonstrates four, and its corrected accounting changes no
test or production assertion. Actual installed lifecycle checks remain required
for the new wheel.

Independent review moved the grace calculation inside the existing cleanup
`try` boundary. An invalid timeout must still reach the forced-removal attempt,
as it did before this change. A NaN regression covers that boundary without
claiming an invalid transport timeout can succeed. The final exact source passed
**22 cases on each Python version** (`20261104T163557795911Z` and
`20261104T163558385133Z`); the earlier 21-case receipts retain their original
pre-review scope.

## Installed and actual lifecycle acceptance

Runtime commit `75026ec67a34d2ce64f31854bf0bcb8e9c7f910e` produced identical
wheel bytes in two independent offline builds, SHA-256
`250b7ceb95152df711ba7f74cfd0e22987892efc4d74b0b994316dd5966b6a28`.
Fresh installed environments passed **22 cases each** on Python 3.10 and 3.13.
Each then passed both unchanged actual rootless Podman lifecycle cases using the
immutable root-default Ubuntu image: missing workspace creation and orphan
cleanup that preserves another execution. Package inventories, installed RECORD
checks, image identity and prior environments stayed unchanged; neither run
left a new container.

The task receipt `stop-deadline-acceptance/accepted.json` (SHA-256
`b93541e3d1ae50693681830e5eb29dcf675a06f5ab91631d2268ca9cf6fa23ca`)
binds all 48 checks, raw reports/JUnit, exact source/test bytes and both builds.
Earlier failed receipts remain unchanged. This documentation successor does not
replace the tested runtime artifact. The shared final Hebe pin/combination,
integrated-main verification and selected Linux/NVIDIA handoff remain separate
delivery requirements.
