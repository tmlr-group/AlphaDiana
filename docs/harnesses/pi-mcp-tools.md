# Task-granted MCP tools in Pi

Pi evaluation can use an operator-declared MCP stdio service through
`agent.config.tool_session`. Diana owns one service, endpoint and receipt per
task. Pi registers the service's granted functions; scientific execution and
artifacts stay in the provider. No Diana `sandbox` is passed to Pi.

Install `alphadiana[mcp-tools]` in the Diana host environment. The declared
service interpreter needs its own installed provider dependencies. Ordinary Pi
without `tool_session` keeps its existing tools and has no MCP dependency.
Rebuild/select the immutable [native image](native-podman.md) with the updated
bridge. The Pi extension is packaged with Diana and staged read-only for each
task; it is not a candidate extension.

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

`server` accepts an absolute installed `command`, explicit string `args`,
optional string `env` bindings and an optional existing absolute `cwd`.
Use environment bindings for provider credentials. The service declaration,
backend credentials and configuration files stay on the host. The literal
argument `{task_session_id}` is replaced with that solve's session ID.
The factory must return Apollo's authoritative `BioScientificToolExecutor`;
Diana does not reproduce its schemas or numerical methods.

By default only the granted MCP tools are active in Pi. Three optional settings
change that. `native_tools` keeps listed Pi built-in tools (`read`, `bash`,
`edit`, `write`, `grep`, `find`, `ls`) active beside the grants, and requires
the Podman runtime so Pi cannot reach host files. `image_history_messages`
keeps pixels only in the newest N image-bearing messages of each model request.
`receipt_results: digest` stores each result's SHA-256 and size instead of its
content, which keeps receipts small for image observations.

Pass `tool_session` alongside the existing `image`, `model`, `api_base` and
timeout settings when configuring `PiAgent` or `ad.agent("pi", ...)`.
Every public task must independently grant a nonempty subset:

```python
from alphadiana.benchmarks.base import BenchmarkTask

task = BenchmarkTask(
    task_id="public-bio-task",
    problem="Read the granted artifact and report its public evidence.",
    ground_truth=None,
    metadata={"mcp_tool_grants": ["artifact_get"]},
)
```

The benchmark's `public_task()` must deliberately retain these public grants.
There is no implicit fallback to the whole operator catalog. This integration does not
modify a benchmark projection or connect a baseline. Operator factories must
bind each service to public artifacts and the scheduled task; a tool-name grant
does not authorize private evaluator data. A session ID alone is not an artifact
or scientific-input identity check.

For public workspace tools, an operator may explicitly set
`tool_session.allow_candidate_extensions: true`. This requires Pi in a
network-isolated Podman container, an explicit `max_calls` equal to
`agent.config.max_tool_calls`, and empty `native_tools` and `files` lists.
The host enforces the grant catalog and dispatch budget. Pi starts with built-in
tools disabled. Diana checks the host call ledger against the retained Pi
trajectory before accepting the response. Use providers whose complete allowed
surface is safe to expose to candidate code inside a public task. The default
keeps candidate extensions and MCP tool sessions separate.

The provider loads its configuration and validates actual data contents: task
membership, ordered axes, shapes, finite values and applicable numerical checks.
For task-specific JSON configuration, supply an independently approved expected
configuration file, prepared from the task composition before execution:

```python
tool_session["files"] = [{
    "path": "/srv/bio/task-provider.json",
    "expected_path": "/srv/bio/approved-task-provider.json",
}]
```

The owner reads the expected JSON once before starting the provider and compares
the actual configuration values before startup, before forwarding a call or
returning a cached replay, and after shutdown. Whitespace and object-key order are
immaterial; changed effects, candidate lists or bindings fail the session.
Each file is limited to 32 MiB. Both paths must identify absolute regular files
without symlink components and must refer to different files. Keep the expected
file operator-owned, outside public attachments; do not derive it by reopening
the configuration being checked. Only paths enter job configurations, logs and
saved plans. Parsed expected values remain private to the host session and are
cleared at shutdown. These checks complement scientific validation in the provider.
File decimals are compared exactly without binary floating-point rounding;
integer/fractional representations and signed zero remain distinct. Numerically
equal fractional spellings such as `0.9` and `0.90` are equivalent. Non-JSON
constants and duplicate object keys are rejected. Requests beyond the global
attempt limit return the budget error before inspecting bound files; shutdown
still checks the configuration.

These references do not freeze file contents across workflow runs. Runner refuses
to reuse saved results for sessions with file bindings, including campaign runs;
single runs need a new `run_id` even for an unchanged expected file. For a
campaign, create a new plan with a new `campaign_id` to generate new variant run
IDs; campaign manifests do not accept `run_id`, and reloading a frozen plan keeps
its original IDs. This prevents a partial
restart from mixing samples after both files are updated in place. Pi sessions
without file bindings retain their existing resume behavior.

The old `sha256` binding shape is rejected. Existing JSON configurations migrate
to `expected_path`; non-JSON bindings require a JSON configuration migration or
provider-owned content validation. Arbitrary byte-file guards are no longer supported.

## Execution and receipts

Both the supported Linux `runtime=process` profile and rootless Podman use the
same service and task endpoint. Process ownership remains Linux-only; this
change does not bypass the macOS native ownership capability probe. In Podman, the endpoint is
reached through `host.containers.internal` over the existing native network.
Each solve gets an ephemeral bearer credential. Default Pi tools and inherited
extensions are disabled; only the task's selected functions are active.

Schemas, names and arguments are forwarded to the provider. Text and image
content reach Pi directly; other MCP blocks are represented as JSON text, with
the complete result retained in the receipt. Known credential values are
redacted. Persistence also applies Diana's sensitive-field policy; explicit
`catalog_redacted` and `result_redacted` flags distinguish that projection from
the forwarded catalog/result values. A sensitive-looking schema property name
does not change the schema sent to Pi.

The final `AgentResponse.metadata.mcp_tool_session` has schema
`alphadiana.mcp-tool-session.v2` and records task/session identity, the selected
catalog, registration acknowledgement, calls, results and shutdown status.
Registration compares the active names and the definitions exposed by Pi's
`getAllTools()` registry with the provider catalog, including descriptions and
parameter schemas. It does not inspect a model provider's internal schema rewrite.
Schema numbers must retain their effective JavaScript numeric values;
request replay compares the complete tool name and arguments received by the
host. Object-key order is immaterial; booleans differ from numbers. Direct Python
calls first normalize arguments to the JSON tree sent over MCP, converting tuples
to arrays. They preserve integer/float representation and signed zero, which replay checks
distinguish. Pi's JSON serialization normalizes integral numbers and signed zero
before they reach the host; replay compares those transmitted values.
Redundant catalog, result, extension and declaration
fingerprints are absent. Historical v1 receipts remain ordinary saved metadata. Counts distinguish client
attempts, forwarded MCP calls, successful/tool-error results and replayed calls.
`actual_calls` counts forwarded MCP RPCs; provider-owned scientific receipts
remain inside their native results and determine scientific resource usage.

- `max_calls` defaults to 50 and charges every attempt, including invalid and
  replayed requests. Evidence is bounded at that limit; later rejections only
  increase `attempts`. Pi disables its active tools when no attempts remain.
- The same call ID and arguments replay the retained result without another
  RPC. Reusing that ID with different arguments is rejected. An unknown outcome
  after timeout or transport loss is fatal and is never retried automatically.
- `call_timeout_s` defaults to 30; `startup_timeout_s` defaults to 15. The
  configured task deadline also covers service startup and all calls. Protocol
  cleanup follows the task deadline and may add shutdown time.
- `max_request_bytes` and `max_result_bytes` default to 1 MiB. Oversized results
  fail explicitly; they are not silently truncated into apparently valid data.
  The request limit also applies to the actual registration body. An oversized
  acknowledgement fails registration; `registration_request_bytes` records its
  declared HTTP body length without reading beyond the configured limit.
- Ordinary MCP `isError` results are visible as Pi tool errors and may be
  followed by further authorized calls. Missing tools/registration, changed
  inputs, broken service transport or failed cleanup raise an error with a
  partial receipt; they cannot become a normal completed answer.

The endpoint and SDK stdio client close before the final receipt is returned.
A bounded final ping detects a service that disappeared without a tool call.
The MCP SDK owns subprocess shutdown; Apollo's service closes its own bridge
and scientific resources. Candidate extensions are disabled by default; only
the explicitly admitted public-tool composition described above is supported.
Enabled native training capture remains incompatible.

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
same task-owned MCP session. Bind a public, operator-approved H5AD and its
artifact ID. Use `--groupby` to enable `single_cell_energy_distance`,
`--label-key` to enable `single_cell_clustering_scores`, or both when the file
contains both sets of columns.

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

Grant only the tool IDs needed by each task through `mcp_tool_grants`. The
caller supplies an optional ordered `groups` list for energy distance and an
empty object for scoring. Results include the approved artifact ID and the
columns used. Use the same ID in the task's public artifact catalog. The H5AD
is opened read-only, and tool arguments have no file paths or column selectors.

- Energy distance uses `obsm["X_pca"]` by default and returns the ordered group
  labels and full square matrix. `--distance-embedding` sets the operator's
  representation. Callers can select up to 32 groups of up to 128 characters
  each. Omit `groups` to use the observed order if there are at most 32 groups.
- Clustering scores use the saved `obs["leiden"]` and `obsm["X_emb"]` by default.
  `--cluster-key` and `--cluster-embedding` select other saved assignments and
  representations. The tool returns only the six BioLLM scores. The standalone
  [clustering workflow](../../extensions/bio/docs/analysis/biollm-clustering.md) creates the assignments and UMAP.

Each input may contain up to 4,096 uniquely identified cells and 512 components
in each selected representation. The Pi session still enforces its request,
result and deadline limits. Use the existing Python and CLI analysis interfaces
for larger inputs and the full pertpy and BioLLM reports, including the
[batch-evaluation workflow](../../extensions/bio/docs/analysis/biollm-batch.md).
