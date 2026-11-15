# Optional observation storage backend

Diana's native workspace keeps its current result, review, experiment and job
owners. The optional Langfuse engine is packaged under Core infrastructure;
it does not introduce another Runner or scorer. Default imports and offline
inspection need no engine, SDK, Node runtime or model calls.

Install the paired Core/GUI/Diana wheels, then follow Core's
[service operations](https://github.com/tmlr-group/AlphaCore/blob/codex/native-workspace-completion/docs/langfuse-services.md).
The supported CPU profile uses six digest-pinned rootless Podman services,
Langfuse 4.77.0 and loopback-only ports. Lifecycle operations are explicit CLI
commands. `--engine-profile` on the packaged GUI adds read-only status for the
configured default workspace; other workspace mappings receive no engine data.
It never starts services or publishes evidence.

Coordinated backup requires the canonical native job snapshot owner and stopped
engine writers. Core records separate native and engine cuts, verifies volume
inventory digests, and restores into new owned volumes. Diana restores the exact
native bundle with no dispatch; trusted identity-root rebind remains explicit.
The supported staged 4.76.0→4.77.0 upgrade retains the old snapshot for recovery
into a separate old-release profile. Interrupted imports cannot start or be
read by concurrent service lifecycle operations.

The actual CPU qualification restored eleven native state components and the
same SDK observation identity, IO and metadata. Separate probes exercised the
upgrade, old-snapshot rollback and killed-web recovery. Core's bounded JSON OTLP
transport published 105 constructed observations, read three cursor pages and
verified stable identities on replay. These checks used no real model calls.

Native source indexing and remote OTLP publication remain distinct. The current
Core transport returns accepted/partial/unknown/rejected receipts and supports
observations-first reads; a native durable publication queue, capture binding
and remote reconciliation are still required by #152. This profile alone does
not enable live mirroring, multi-workspace project provisioning or licensed
upstream capabilities. Credentials remain server-side in private files.
