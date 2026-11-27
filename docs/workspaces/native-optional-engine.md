# Historical observation storage deployment

Use this record with the matching archived release. Current deployments use the
[native observation lifecycle](native-observation-lifecycle.md).

Diana's native workspace keeps its current result, review, experiment and job
owners. The optional Langfuse engine is packaged under Core infrastructure;
it does not introduce another Runner or scorer. Default imports and offline
inspection need no engine, SDK, Node runtime or model calls.

Install the paired Core/GUI/Diana wheels for the [workspace profile](native-research-workspace.md#install-and-operate).
On a Linux host with rootless Podman, create an engine profile, allow the
first start to fetch the pinned images, and check service health:

```sh
python -m alphacore.services.langfuse --directory ./engine init
python -m alphacore.services.langfuse --directory ./engine start --pull
python -m alphacore.services.langfuse --directory ./engine doctor
```

`init` creates a private profile directory containing backend credentials.
`doctor` reports process and service readiness. To stop the profile, run
`python -m alphacore.services.langfuse --directory ./engine stop`.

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
observations-first reads. The native durable publication queue, capture binding
and remote reconciliation are covered in the
[observation lifecycle acceptance report](../validation/native-observation-lifecycle-acceptance.md).
This profile alone does
not enable live mirroring, multi-workspace project provisioning or licensed
upstream capabilities. Credentials remain server-side in private files.

The additional 4.80.0 AI beta profile uses a separate immutable image lock and
explicit `--ai-profile` configuration. Gateway adds one owned service and a
loopback port; Halo has an explicit provider reference and concurrency bounds.
Actual seven-writer snapshot/restore preserves engine identities, defaults AI
off on recovery, and requires separate readmission before model access. See
[beta acceptance](../validation/native-beta-acceptance.md). It does not change the
default 4.77.0 deployment or admit an automatic upgrade between these releases.
