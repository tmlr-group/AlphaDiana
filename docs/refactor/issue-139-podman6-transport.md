# Podman 6 native model transport

The actual rootless Podman 6.0.2 Mac lane exposed a compatibility defect before
model execution: all fifteen native-image cases failed at container creation
because the engine removed `slirp4netns`. The preserved diagnostic records the
server refusal. This is a semantic compatibility repair after the ownership
moves, not evidence that those moves changed the native request protocol.

`PodmanCLI.host_loopback_network()` reads the connected server's `info` JSON.
Positive server majors below 6 retain the existing
`slirp4netns:allow_host_loopback=true` behavior; major 6 uses `pasta`. Unreadable,
failed, zero or future-major version detection refuses before container creation.
The client executable's version cannot select a remote server's transport.

Solve verifies this prerequisite before creating an owned workspace or
container, and records the actual selected mode as additive `podman_network` runtime metadata. Read-only root/input mounts,
UID 1000, dropped capabilities, no-new-privileges, owned work/tmp filesystems,
timeouts and cleanup are unchanged. Process mode does not query Podman. Generic
explicit container network choices remain unchanged. Measurement callers can
explicitly select `transport_network="pasta"`; their existing host/slirp choices
and default remain intact. The optional measurement test lane can use
`ALPHAHEBE_MEASUREMENT_TRANSPORT_NETWORK=pasta` without changing its test cases.
Capture records, protected scoring and strict public wire schemas are unchanged.

The official [Podman 6 release notes](https://github.com/podman-container-tools/podman/releases/tag/v6.0.0)
record removal of slirp4netns. The [run documentation](https://docs.podman.io/en/latest/markdown/podman-run.1.html#network-mode-net)
describes isolated pasta networking and host access through
`host.containers.internal`; Mac machine hostnames are resolved through gvproxy.
The task's exact-sandbox probe on the actual rootless 6.0.2 engine passed with one
localhost HTTP nonce request, retained all sandbox restrictions, and verified
owned cleanup and unchanged image identity. It did not call a model or qualify
all fifteen native runtime cases.

Focused source contracts cover server 3/4/5/6 selection, remote/client version
mismatch, malformed and failed detection, future-major refusal, unchanged
explicit policies, real create argument construction and observed mode metadata.
The explicit measurement setup-to-runtime-replacement ordering is also covered,
so a custom transport does not trigger native default version detection. The
first fixture used `image exists` while the actual wrapper uses `image
inspect`; that fixture-only mismatch is preserved in the first failed receipt.
Eight unchanged HTTP capture cases also require host socket permission and are
kept separate from the restricted agent's failure evidence.

The corrected focused source gate passed **81 tests, zero failures or skips**
on the Mac host (`20261104T151053155575Z`, unchanged source fingerprint
`e2dd7c1d94410b39fe73573d5cfc965391278ad174b6e7e58e549835520a7a5f`).
Independent source review accepted the final solve-only admission and actual
measurement ordering regression. The earlier 78-case host pass binds the
pre-review setup ordering and is retained as historical evidence.

The earlier full installed matrices (2,257 passed and 76 skipped on each Python
version) and the one-call external adapter acceptance bind the preceding
structural wheel. This runtime repair requires a new exact candidate, focused
installed checks, native/measurement execution, and the final
combination gates before Mac acceptance. No Linux GPU or paid-model claim is
made here.

## Task containers and final bounded gate

The shared selector is named `host_loopback_network()` because task-container
startup and native model transport now use the same Podman mechanism.
TerminalBench/verifier replay chooses that default only when `podman_network`
is absent. Explicit `none`, `host`, `pasta`, slirp, empty-string and null values
retain their prior meaning; Docker never queries this Podman selector. Unknown
or failed default detection occurs before container launch and does not enter
the container-start retry loop.

Native solve forwards its remaining task budget to the version query and refuses
an already expired budget or a late query result before creating a workspace or
container. Explicit measurement transport still bypasses default detection.
The final focused Mac host gate passed **112 tests, zero failures or skips**
(`20261104T152537136072Z-podman6-final-deadline-host313`, unchanged fingerprint
`aca1b34ef34dfac0e11f1e3c60c24712c43d1a247b4d46224ce4d0c72525b66f`).
The extra tests cover omitted versus explicit task-container policy, unchanged
Docker command construction, deadline forwarding, no-effect expired admission,
and existing bridge/persistence/HTTP capture regressions. One new Docker fixture
initially expected only the run command; the unchanged production path also
executes its log-directory creation command. The corrected assertion retains
both calls and the failed receipt.

Required remaining real checks for this repair are the native-image lane, the
Linux process/Pi lane inside the Mac VM, two rootless lifecycle cases, nine
measurement cases and one Podman verifier replay. An unavailable ZeroClaw image
is an unselected optional prerequisite, not a new mandatory Rust build. The
existing Harbor hook/replay proof retains exact hook, replay and test bytes;
this patch changes only the Podman default branch. Historical exported-math
Docker evidence remains labelled with its original revision. Neither historical
receipt is relabelled as execution against this new wheel.
