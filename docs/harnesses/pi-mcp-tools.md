# Task-granted MCP tools in Pi

Pi evaluation can use an operator-declared MCP stdio service through
`agent.config.tool_session`. Diana owns one service, endpoint and receipt per
task, and Pi registers only the functions that task grants. Scientific execution
and artifacts stay in the provider; no Diana `sandbox` is passed to Pi.

Setup:

1. Install `alphadiana[mcp-tools]` in the Diana host environment. The declared
   service interpreter needs its own installed provider dependencies.
2. Rebuild/select the immutable [native image](native-podman.md) with the matching
   bridge. The Pi extension is packaged with Diana and staged read-only for each
   task; it is not a candidate extension.
3. Declare `tool_session` and grant tools per task (below).

Ordinary Pi without `tool_session` keeps its existing tools and has no MCP
dependency. Enabled native training capture is incompatible with `tool_session`.

## Bind the service and task grants

Reuse Apollo's public declaration when composing a Bio service:

```python
from pathlib import Path
from alphaapollo.domains.bio.tools.mcp import bio_external_bridge

server = bio_external_bridge(
    factory="my_bio_provider:make_executor",
    config=Path("/srv/bio/task-provider.json"),
    tool_ids=["artifact_get"],
    max_tool_calls=10,
    timeout_s=30,
)
server["args"] += ["--session-id", "{task_session_id}"]
tool_session = {
    "server": server,
    "tool_ids": ["artifact_get"],
    "max_calls": 10,
    "call_timeout_s": 30,
}
```

The factory must return Apollo's authoritative `BioScientificToolExecutor`; Diana
does not reproduce its schemas or numerical methods.

`server` fields:

| Field | Rule |
| --- | --- |
| `command` | Absolute installed executable. |
| `args` | Explicit strings. The literal `{task_session_id}` is replaced with the solve's session ID. |
| `env` | Optional string bindings; use them for provider credentials. |
| `cwd` | Optional existing absolute directory. |

The service declaration, backend credentials and configuration files stay on the
host.

Optional `tool_session` settings that change what Pi sees (by default only the
granted MCP tools are active):

| Setting | Effect |
| --- | --- |
| `native_tools` | Keeps the listed Pi built-in tools (`read`, `bash`, `edit`, `write`, `grep`, `find`, `ls`) active beside the grants. Requires the Podman runtime so Pi cannot reach host files. |
| `image_history_messages` | Positive integer N: keeps pixels only in the newest N image-bearing messages of each model request. |
| `receipt_results` | `full` (default) or `digest`: store each result's SHA-256 and size instead of its content, keeping receipts small for image observations. |

Pass `tool_session` alongside the existing `image`, `model`, `api_base` and
timeout settings when configuring `PiAgent` or `ad.agent("pi", ...)`. Every public
task must independently grant a nonempty subset:

```python
from alphadiana.benchmarks.base import BenchmarkTask

task = BenchmarkTask(
    task_id="public-bio-task",
    problem="Read the granted artifact and report its public evidence.",
    ground_truth=None,
    metadata={"mcp_tool_grants": ["artifact_get"]},
)
```

Grant rules:

- The benchmark's `public_task()` must deliberately retain these public grants.
  There is no implicit fallback to the whole operator catalog.
- This integration does not modify a benchmark projection or connect a baseline.
- Operator factories must bind each service to public artifacts and the scheduled
  task. A tool-name grant does not authorize private evaluator data, and a session
  ID alone is not an artifact or scientific-input identity check.

### Candidate extensions with public tools

The default keeps candidate extensions and MCP tool sessions separate. For public
workspace tools, an operator may set `tool_session.allow_candidate_extensions: true`.
It requires:

- Pi in a network-isolated Podman container;
- an explicit `max_calls` equal to `agent.config.max_tool_calls`;
- empty `native_tools` and `files` lists.

The host enforces the grant catalog and dispatch budget, Pi starts with built-in
tools disabled, and Diana checks the host call ledger against the retained Pi
trajectory before accepting the response. Use only providers whose complete
allowed surface is safe to expose to candidate code inside a public task.

### Bind expected configuration files

The provider loads its configuration and validates actual data contents: task
membership, ordered axes, shapes, finite values and applicable numerical checks.
For a task-specific JSON configuration, also supply an independently approved
expected configuration, prepared from the task composition before execution:

```python
tool_session["files"] = [{
    "path": "/srv/bio/task-provider.json",
    "expected_path": "/srv/bio/approved-task-provider.json",
}]
```

**Checks.** The owner reads the expected JSON once before starting the provider,
then compares the actual configuration values before startup, before forwarding a
call or returning a cached replay, and after shutdown. Changed effects, candidate
lists or bindings fail the session. These checks complement scientific validation
in the provider.

**Comparison rules.**

- Whitespace and object-key order are immaterial.
- Decimals are compared exactly, without binary floating-point rounding.
  Integer/fractional representations and signed zero stay distinct; equal
  fractional spellings such as `0.9` and `0.90` are equivalent.
- Non-JSON constants and duplicate object keys are rejected.
- Requests beyond the global attempt limit return the budget error before
  inspecting bound files; shutdown still checks the configuration.

**File rules.**

- Each file is limited to 32 MiB.
- Both paths must be absolute regular files without symlink components, and must
  refer to different files.
- Keep the expected file operator-owned and outside public attachments; do not
  derive it by reopening the configuration being checked.
- Only paths enter job configurations, logs and saved plans. Parsed expected values
  stay private to the host session and are cleared at shutdown.
- The `sha256` binding shape is rejected. Migrate JSON configurations to
  `expected_path`; non-JSON bindings need a JSON configuration or provider-owned
  content validation. Arbitrary byte-file guards are not supported.

**Resume.** Bindings do not freeze file contents across workflow runs, so Runner
refuses to reuse saved results for sessions with file bindings, including campaign
runs. This prevents a partial restart from mixing samples after both files are
updated in place.

- Single runs need a new `run_id`, even for an unchanged expected file.
- For a campaign, create a new plan with a new `campaign_id` to generate new
  variant run IDs. Campaign manifests do not accept `run_id`, and reloading a
  frozen plan keeps its original IDs.
- Pi sessions without file bindings keep the normal resume behavior.

## Execution and receipts

The supported Linux `runtime=process` profile and rootless Podman use the same
service and task endpoint. In Podman, the endpoint is reached through
`host.containers.internal` over the native network. Process ownership remains
Linux-only; `tool_session` does not bypass the macOS native ownership capability
probe.

Each solve gets an ephemeral bearer credential. Default Pi tools and inherited
extensions are disabled; only the task's selected functions are active.

**Forwarding.** Schemas, names and arguments are forwarded to the provider. Text
and image content reach Pi directly; other MCP blocks are represented as JSON
text, with the complete result kept in the receipt. Known credential values are
redacted. Persistence also applies Diana's sensitive-field policy; the
`catalog_redacted` and `result_redacted` flags distinguish that projection from
the forwarded values. A sensitive-looking schema property name does not change the
schema sent to Pi.

**Limits and failure behavior.**

| Setting / case | Behavior |
| --- | --- |
| `max_calls` (default 50) | Charges every attempt, including invalid and replayed requests. Evidence is bounded at the limit; later rejections only increase `attempts`. Pi disables its active tools when no attempts remain. |
| Repeated call ID | Same ID and arguments replay the retained result without another RPC; the same ID with different arguments is rejected. |
| Unknown outcome | After a timeout or transport loss the session fails and the call is never retried automatically. |
| `call_timeout_s` (default 30), `startup_timeout_s` (default 15) | The task deadline also covers service startup and all calls. Protocol cleanup follows the task deadline and may add shutdown time. |
| `max_request_bytes`, `max_result_bytes` (default 1 MiB each) | Oversized results fail explicitly, never silently truncated. The request limit also applies to the registration body. An oversized acknowledgement fails registration; `registration_request_bytes` records its declared HTTP body length without reading beyond the limit. |
| MCP `isError` result | Shown to Pi as a tool error; further authorized calls may follow. |
| Missing tools/registration, changed inputs, broken transport, failed cleanup | Raise an error with a partial receipt; never a normal completed answer. |

**Receipt.** `AgentResponse.metadata.mcp_tool_session` has schema
`alphadiana.mcp-tool-session.v2` and records task/session identity, the selected
catalog, registration acknowledgement, calls, results and shutdown status. Earlier
v1 receipts remain ordinary saved metadata.

- Registration compares the active names and the definitions exposed by Pi's
  `getAllTools()` registry (including descriptions and parameter schemas) with the
  provider catalog. It does not inspect a model provider's internal schema rewrite.
  Schema numbers must keep their effective JavaScript numeric values.
- Replay compares the complete tool name and arguments received by the host.
  Object-key order is immaterial; booleans differ from numbers. Pi's JSON
  serialization normalizes integral numbers and signed zero before they reach the
  host. Direct Python calls first normalize arguments to the JSON tree sent over
  MCP (tuples become arrays) but keep integer/float representation and signed
  zero, which replay distinguishes.
- Counts distinguish client attempts, forwarded MCP calls, successful/tool-error
  results and replayed calls. `actual_calls` counts forwarded MCP RPCs;
  provider-owned scientific receipts stay inside their native results and
  determine scientific resource usage.
- Catalog, result, extension and declaration fingerprints are not recorded
  separately.

**Shutdown.** The endpoint and SDK stdio client close before the final receipt is
returned, and a bounded final ping detects a service that disappeared without a
tool call. The MCP SDK owns subprocess shutdown; Apollo's service closes its own
bridge and scientific resources.

### Direct clients

Direct clients can use the same task owner without Pi:

```python
from alphadiana.harness.pi.tool_session import TaskToolSession

with TaskToolSession(tool_session, task_id=task.task_id,
                     tool_ids=task.metadata["mcp_tool_grants"]) as session:
    reply = session.call("read-1", "artifact_get", {"artifact_id": "PUBLIC_ID"})
session.raise_if_failed()
receipt = session.receipt()
```

## Single-cell tools on an approved H5AD

Install `alphadiana[bio,mcp-tools]`. The Diana single-cell provider runs in the
same task-owned MCP session. Bind a public, operator-approved H5AD and its artifact
ID, and enable tools by the columns the file contains:

| Flag | Enables |
| --- | --- |
| `--groupby <obs column>` | `single_cell_energy_distance` |
| `--label-key <obs column>` | `single_cell_clustering_scores` |

```python
tool_session = {
    "server": {
        "command": "/srv/diana/bin/python",
        "args": [
            "-m", "alphadiana.harness.pi.single_cell_mcp", "/srv/bio/public-cells.h5ad",
            "--artifact-id", "public-cells-v1", "--groupby", "perturbation",
            "--label-key", "celltype",
        ],
    },
    "tool_ids": ["single_cell_energy_distance", "single_cell_clustering_scores"],
    "max_calls": 4,
}
```

Grant only the tool IDs each task needs through `mcp_tool_grants`, and use the same
artifact ID in the task's public artifact catalog. The H5AD is opened read-only;
tool arguments carry no file paths or column selectors. Results include the
approved artifact ID and the columns used.

- **Energy distance.** Arguments: an optional ordered `groups` list (up to 32
  groups of up to 128 characters each). Omit `groups` to use the observed order
  when there are at most 32 groups. Uses `obsm["X_pca"]` by default
  (`--distance-embedding` selects another representation) and returns the ordered
  group labels and the full square matrix.
- **Clustering scores.** Arguments: an empty object. Uses the saved `obs["leiden"]`
  and `obsm["X_emb"]` by default (`--cluster-key` and `--cluster-embedding` select
  other saved assignments and representations) and returns only the six BioLLM
  scores. The standalone
  [clustering workflow](../../extensions/bio/docs/analysis/biollm-clustering.md)
  creates the assignments and UMAP.

Each input may contain up to 4,096 uniquely identified cells and 512 components
in each selected representation; the Pi session still enforces its request,
result and deadline limits. For larger inputs and the full pertpy and BioLLM
reports, use the existing Python and CLI analysis interfaces, including the
[batch-evaluation workflow](../../extensions/bio/docs/analysis/biollm-batch.md).
