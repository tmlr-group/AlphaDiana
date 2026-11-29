# Native research workspace

Native [object exports and schedules](native-object-exports.md) reuse the durable
public export owner and the server's workspace grants. Their optional receiver
and polling require explicit configuration.

Diana owns research state and admission. Core supplies the optional HTTP server,
packaged GUI, identity, transport, generation and thin clients. The profile uses
one SQLite workspace store and ordinary Diana JobManager/Runner/scorer owners.
The packaged dashboard serves the workspace without a Node runtime. Default imports and
offline analysis start no server, scheduler, model or worker service.

## Install and operate

Install `alphadiana[workspace]` with the matching approved provider combination.
The [workspace extra and base dependencies](../../pyproject.toml) specify the
required Core, GUI, and CLI versions. GUI candidate wheels include frontend assets.
Check [artifact availability](../getting-started/installation.md#install-the-package)
before selecting this profile.

```sh
alpha-evaluation-dashboard --results-dir ./results --configs-dir ./configs --port 8000
alpha-evaluation-dashboard --results-dir ./results --doctor
```

Open `http://127.0.0.1:8000/research`. The default is an explicit local operator
profile. The launcher binds loopback. Use a deliberate authenticated reverse
proxy/SSH forward for remote access; this launcher does not provision public TLS.

For multiple users, initialize one server credential authority:

```sh
alpha-evaluation-dashboard --results-dir ./results --configs-dir ./configs \
  --identity-dir ./identity --workspace-id team \
  --register-workspace other ./other-results --bootstrap-admin operator --doctor
alpha-evaluation-dashboard --results-dir ./results --configs-dir ./configs \
  --identity-dir ./identity --workspace-id team
```

The first command prompts for the initial password. The GUI supports sign-in,
one-use invitation acceptance, workspace switching, membership roles and scoped
keys. Viewer reads; reviewer additionally submits reviews/discussions; editor
also edits assets/cases and admits bounded trials/experiments; admin additionally
manages members, provider connections, notification delivery, private backups and
retention. Fresh server authorization checks role, expiry and revocation on every
request. Historical author/credential identifiers survive revocation.

Passwords are scrypt-hashed. Opaque session/key tokens are returned once; the
server stores token hashes. Browser session tokens stay in session storage.
Protect the identity directory and private backups as credentials.

## Provider and notification admission

In authenticated mode, provider and callout grants default to empty. An operator
supplies `--workspace-policy policy.json`; users cannot introduce arbitrary server
secret references or endpoints. Example server-owned policy:

```json
{
  "providers": {"team": [{
    "name": "Approved model",
    "base_url": "https://provider.example/v1",
    "model": "approved-model",
    "credential_ref": "TEAM_MODEL_KEY",
    "allowed_models": ["approved-model"],
    "capabilities": {"stream": true, "tools": false, "structured_output": false}
  }]},
  "callouts": {"team": ["local-receiver"]}
}
```

Set keys in the server environment or its explicitly loaded dotenv file. Browser,
MCP and agent exports receive references, never resolved backend keys. Studio
shows approved profiles. Each launch requires explicit physical-call, output-token
and deadline admission; SDK retries are disabled. Closing a page does not launch
or replay work. An interrupted dispatched call becomes uncertain and requires
reconciliation rather than automatic paid retry.

`--callout-targets targets.json` supplies server-owned IDs with `url`,
`credential_ref` and optional same-authority `receipt_url`. Payloads contain IDs
and digests. HMAC and idempotency headers support local receiver qualification.
Prepare, send and reconcile are separate operations. A timeout retains an unknown
effect; reopening never blindly resends it. No external destination is enabled by
installation.

Alert polling defaults off. `--monitor-interval SECONDS` explicitly enables polling
for the default workspace only. Authenticated polling resolves the live scoped
service credential named by `--monitor-token-ref` on each tick. It needs read and
notify scopes. `--deliver-alerts` separately enables admitted delivery. Revocation
stops authorized polling; a browser user's session is not retained as a worker
credential. Other workspaces require their own explicitly configured process.

## Use the workspace

- **Research:** inspect exact saved source rows; create rubric queues; preserve
  drafts; accept immutable reviews; discuss/quote/reply/react/mention; assign a
  queue; create/edit/import/archive cases and freeze exact ordered inputs.
- **Studio:** version text/chat prompts and safe multi-file skill bundles; inspect
  diffs/history; move protected labels; open a saved request as a new draft;
  prepare A/B trials with exact resolved prompt/skill/config/connection content.
  Consumed provenance is retained. Changing a label cannot alter prepared work.
- **Evaluators:** bind a versioned typed rubric and reference-free input protocol,
  preview deterministic sampling/volume, then run bounded builtins or admitted LLM
  judges. Observation and trajectory inputs remain distinct. Scores are ancillary;
  official scorer values stay unchanged. Generic host code is unavailable.
- **Experiments:** consume a frozen text-case set through ordinary jobs/Runner.
  Paired or seeded assignments freeze before dispatch. Inspect failed attempts,
  official scores, exact provenance and source-linked comparison. An administrator
  approves a baseline explicitly; gate evaluation cannot approve one.
- **Monitoring:** use one bounded metric query for table/chart/Pulse and source
  drilldown. Save/import/clone portable dashboards. Explicit thresholds retain
  healthy/warning/alert/no-data, cooldown, recovery and delivery receipts. Missing
  usage/cost/timing stays unknown; zero and negative values remain valid.
- **Assistant:** select admitted public evidence and a budgeted connection. Cited
  findings link to actual selected sources; hypotheses remain distinct. Preview
  and explicitly approve permitted queue/case actions through canonical owners.
  Native assistant runs have their own event history/cancel/reopen lifecycle.
  [Conversation and read-tool admission](native-assistant-conversations.md) covers
  explicit follow-up turns, durable tool receipts and replay without dispatch.
- **Workspace:** inspect doctor/capabilities, members/keys, public exports, private
  coordinated backup, and explicit retention-impact previews.

[The native observation index](native-observation-index.md) adds bounded live
source batches, typed queries, saved views and offline rebuild to the inspector.

Prepared-dataset and environment restoration remain under their canonical owners.
The text Studio consumer rejects media/environment inputs it cannot execute.
Sources that lack exact call timing or scientific budget provenance remain
explicitly incomplete rather than acquiring fabricated precision.

## API, Python, CLI and MCP

`GET /api/research/operations` discovers versioned capabilities and input schemas.
`POST /api/research/operations/{name}` invokes the same scoped domain operation.
Authenticated requests use `Authorization: Bearer …` and `X-Workspace-Id`. Source
references carry the workspace namespace; cross-workspace links are rejected.
Writes use a stable `request_id`; stale revisions or changed evidence conflict.

```python
import os
from alphacore.workspace import WorkspaceClient

client = WorkspaceClient("http://127.0.0.1:8000", workspace_id="team", token=os.environ["DIANA_WORKSPACE_TOKEN"])
capabilities = client.capabilities()
observations = client.execute("observe", {"run_id": "saved-run", "limit": 20})
```

Use `alpha-workspace --help` for the installed credential-reference options.
`alpha-workspace ... mcp` serves official MCP over stdio. Its default tool profile
is read-only; broader explicit scopes still cannot exceed server credentials.
No client import starts the engine or model runtime. Product agent guidance is in
[`services/research/skills/research-workspace/SKILL.md`](../../alphadiana/services/research/skills/research-workspace/SKILL.md).

For CI, `alpha-workspace ... gate --input gate.json` consumes saved evidence and
the exact policy/baseline. Canonical decisions include their machine exit code:
0 for pass, 1 for quality/critical regression, 2 for incomplete evidence or a
missing/stale approval, and 3 for execution/scoring failure. Transport/input
failure also exits 2 and reports an error on stderr. An older provider without
an explicit exit code retains the historical 0/pass, 3/non-pass client behavior.
See the inert [CI example](../../examples/ci/native-workspace-gate.yml).
It contains no model launch or PR reporting command.

Saved versioned campaigns appear in the same native run selectors and regression
gate. `experiment.population` exposes declared, attempted, terminal and valid-scored
sample counts, retained attempt-record counts, status counts and resource coverage.
The [campaign analysis](../workflows/versioned-campaigns.md#native-comparison-and-gates)
uses the same `RunStatistics` and usage owners in Python, Analyzer, CLI and GUI.

## Export, backup and recovery

Public paginated JSON/CSV exports freeze selected source watermarks. Delayed or
changed rows require a new export. Durable export jobs expose progress, cancellation,
recovery, retained pages and per-page digests. Filesystem output is the qualified
native target; object-store upload/schedules require a separately admitted adapter.

Private backups coordinate the workspace/identity databases, selected declared
source/media files, attempt admissions and canonical JobManager receipts/logs.
Active selected runs must drain before snapshot admission. The native limit is
64 MiB and 10,000 declared files. Native index entries are in the workspace database.

```sh
alpha-evaluation-dashboard --results-dir ./restored-results \
  --restore ./backup.private.json --restore-identity ./restored-identity
```

Restore requires new empty destinations, verifies file digests and SQLite
integrity, and never starts benchmark work. An identity backup retains old trusted
root mappings; a local operator must explicitly rebind a restored root with
`AccessStore.rebind_workspace_root` before serving it. Preserve old state until
the restored profile is checked. Source retention previews enumerate dependencies;
frozen materialized cases survive eligible source deletion. Tombstones block
canonical republishing. Installation does not enable automatic deletion.

Workspace schema 3 adds the native observation index table to earlier workspaces. Unsupported or incomplete
schemas fail explicitly. Keep a private backup before upgrades; inspect doctor,
reopen accepted receipts and verify the source/asset/case identity before use.

## Observation, investigation and serving

Diana owns workspace identity checks, evidence masking, observation streams,
input/output inspection, model prices and the evidence assistant. The
[native observation lifecycle](native-observation-lifecycle.md) covers index
queries, batch recovery and budgeted evaluations. Operators opt in to
observation and evaluator polling separately.

Use the AlphaCore serving package for tenant-scoped OpenAI-compatible
inference. Core generation retains bounded response IDs and Diana records them
alongside its execution evidence.

## Service-owned MCP annotations

Operation capabilities include `description` and explicit boolean MCP annotations
`readOnlyHint`, `destructiveHint`, `idempotentHint` and `openWorldHint`. Diana owns
this classification beside its operation registry. Core's metadata-based MCP
adapter selects default read-only tools from these facts, refreshes them on each
call, and leaves authorization enforcement to Diana. Upgrade this producer with
the matching metadata-based Core MCP adapter.

Native observation batches explicitly identify their OpenTelemetry service as
`diana.native` when checking size and when publishing. Existing batches retain
the same resource identity and instrumentation scope.

## Matching Core installation

The `mac-arm64-core-layout-20261127` manifest records one approved offline
combination with matching Core MCP clients and Diana operation annotations. It
is a macOS ARM64 profile, not a portable artifact set for other platforms. Use
its manifest, registry descriptor and supplied bundle together when qualifying
that profile. The descriptor reserves OCI transport names; it does not establish
publication. Other platforms require their own compatible artifacts and evidence.
See [installation](../getting-started/installation.md) for candidate selection.
