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
There is no implicit fallback to the whole operator catalog. This PR does not
modify a benchmark projection or connect a baseline. Operator factories must
bind each service to public artifacts and the scheduled task; a tool-name grant
does not authorize private evaluator data. A session ID alone is not an artifact
or scientific-input identity check.

Optional `files` bindings seal small provider configuration files:

```python
import hashlib

path = Path("/srv/bio/task-provider.json")
tool_session["files"] = [{
    "path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
}]
```

These regular files are checked before startup, before each forwarded call and
after shutdown (32 MiB per file). They are not mounted into Pi. This does not
hash model weights or large scientific datasets; the provider owns those
bindings. The service executable and arguments receive a declaration identity,
not a claim that all imported provider code was hashed.

## Execution and receipts

Both the supported Linux `runtime=process` profile and rootless Podman use the
same service and task endpoint. Process ownership remains Linux-only; this
change does not relax the macOS capability gate. In Podman, the endpoint is
reached through `host.containers.internal` over the existing native network.
Each solve gets an ephemeral bearer credential. Default Pi tools and inherited
extensions are disabled; only the task's selected functions are active.

Schemas, names and arguments are forwarded to the provider. Text and image
content reach Pi directly; other MCP blocks are represented as JSON text, with
the complete result retained in the receipt. Known credential values are
redacted. Persistence also applies Diana's sensitive-field policy; explicit
`catalog_redacted` and `result_redacted` flags distinguish that projection from
the original catalog/result digests. A sensitive-looking schema property name
does not change the schema sent to Pi.

The final `AgentResponse.metadata.mcp_tool_session` has schema
`alphadiana.mcp-tool-session.v1` and records task/session identity, selected
catalog and its digest, extension digest, file bindings, registration
acknowledgement, calls, results and shutdown status. Counts distinguish client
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
- Ordinary MCP `isError` results are visible as Pi tool errors and may be
  followed by further authorized calls. Missing tools/registration, changed
  inputs, broken service transport or failed cleanup raise an error with a
  partial receipt; they cannot become a normal completed answer.

The endpoint and SDK stdio client close before the final receipt is returned.
A bounded final ping detects a service that disappeared without a tool call.
The MCP SDK owns subprocess shutdown; Apollo's service closes its own bridge
and scientific resources. Simultaneous candidate extensions or enabled native
training capture are rejected for this evaluation-only integration.

Direct clients can use the same task owner without Pi:

```python
from alphadiana.harness.pi.tool_session import TaskToolSession

with TaskToolSession(tool_session, task_id=task.task_id,
                     tool_ids=task.metadata["mcp_tool_grants"]) as session:
    reply = session.call("read-1", "artifact_get", {"artifact_id": "PUBLIC_ID"})
session.raise_if_failed()
receipt = session.receipt()
```

## Local qualification

Use the deterministic model fixture and constructed artifacts, with the real
pinned Pi executable and an installed Apollo provider:

```sh
ALPHADIANA_PI_BIN=/path/to/pi \
ALPHADIANA_APOLLO_PYTHON=/path/to/provider/bin/python \
ALPHADIANA_PI_MCP_IMAGE=sha256:IMAGE_ID \
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q \
  tests/unit/harness/test_pi_mcp_tool_session.py \
  tests/integration/test_pi_mcp_tools.py
```

Host Pi tests, full Podman solves, direct/Apollo comparisons, ordinary tool
errors, unknown timeout/crash outcomes and owned resource cleanup are covered.
The full process-owner cases run only on Linux with `ALPHADIANA_PI_BIN` set.
These checks establish transport behavior, not biological model quality,
scientific precheck admission, a benchmark result or baseline effectiveness.
