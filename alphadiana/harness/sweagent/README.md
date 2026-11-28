# SWE-agent harness and saved evidence

This package owns the optional upstream SWE-agent adapter and its native archive
reader. The upstream runtime retains the agent control loop. Diana supplies
task binding, invocation, capture and response projection.

| Module | Responsibility |
| --- | --- |
| [agent.py](agent.py) | Register `sweagent`, invoke the upstream CLI and retain native failures and history. |
| [evidence.py](evidence.py) | Validate saved trajectory identity and expose native control events offline. |
| [__init__.py](__init__.py) | Preserve SWEAgent, SWEAgentRuntimeError and project_sweagent_history imports lazily. |

Use `from alphadiana.harness.sweagent import SWEAgent` for the supported class.
Runtime composition imports `sweagent.agent`; saved-result inspection imports
`sweagent.evidence`. Reading an archive does not import the upstream SWE-agent
runtime, initialize native transports or register subjects.

The separate [SWE-bench Docker harness](../swebench_docker/README.md) runs
patch-generation agents inside task containers. Its lifecycle remains distinct
from invoking the upstream SWE-agent CLI.

## Verification

From the repository root, run:

```bash
python -m pytest -q tests/integration/test_native_baseline_adapters.py tests/unit/harness/test_sweagent_evidence.py
```

These checks use retained fixtures and controlled native invocations. Running
an actual SWE-agent workload additionally requires the upstream executable,
its model configuration and its own execution environment.

See [the benchmark guide](../../../docs/benchmarks/swebench-verified-mini.md)
for task and scoring responsibilities.
