# Architecture Overview

AlphaDiana turns one YAML experiment config into task-level result records and a run-level report. The implementation is registry-driven: the runner imports built-in modules, resolves the configured benchmark, agent, sandbox, and scorer, and then executes one work item for each `(task_id, sample_index)` pair.

```text
YAML + -o overrides
        |
        v
ExperimentConfig -> ConfigValidator
        |
        v
Runner.setup()
  benchmark registry
  agent registry
  optional sandbox registry
  scorer registry
        |
        v
Runner.run()
  load tasks -> expand samples -> checkpoint filter
  -> dispatch -> agent.solve(task, sandbox)
  -> score -> ResultStore
        |
        v
task JSON + JSONL + artifacts -> RunSummary + report.md
```

Source references in these pages use file paths and symbols rather than mutable source line numbers. The central implementation is `alphadiana/workflows/runner.py` (`Runner.setup` and `Runner.run`).

## Configuration boundary

`ExperimentConfig` lives in `alphadiana/workflows/config/experiment_config.py`. Its top-level fields include:

- component blocks: `agent`, `benchmark`, `scorer`, and optional `sandbox`;
- execution controls: `max_concurrent`, `num_samples`, retries, `redo_all`, and isolation settings;
- output and reporting controls: `output_dir`, `strict_report`, and metadata.

`num_samples` is a per-run choice. The engine does not impose an AIME-specific sample count; pass@k experiments must set the intended value in their own config.

## Dispatch and isolation

The normal dispatcher supports bounded in-process concurrency. Sandboxes may provide a fresh session per task, a pooled session, or a benchmark-specific task-bound session. `swebench_container` requires the current task when creating a session.

See [Sandboxes & Isolation](./sandboxes.md) for backend-specific boundaries.

## Checkpoint semantics

Resume is scorer-aware. Without `--redo-all`, only records for the current scorer whose inferred status is `valid_scored` count as complete. A recorded failure may be rerunnable; an admitted attempt without a committed terminal row is uncertain and refuses resume before setup. Existing tracked histories also refuse in-place redo. Use a distinct run ID for new work. See [resume behavior](engine-and-runner.md) for retry and redo rules.

Supported harness timeouts are a deliberate exception to the intuition that every timeout is incomplete. DirectLLM, OpenCode, OpenClaw, and ZeroClaw can return `finish_reason: timeout` with `score=0`, `correct=false`, timeout metadata, and `score_status: valid_scored`; these rows are checkpoint-complete. Loading also normalizes legacy rows that contain explicit timeout evidence to this scored-zero form.

Provider failures, context overflow, control-plane failures, verifier anomalies, heartbeat/session taint, and other non-timeout errors remain incomplete; their recorded terminal outcomes follow the explicit retry/resume policy. TerminalBench-2 additionally requires actual verifier reward evidence; `skipped_duplicate` is valid only with `verifier_reward_observed=true` and normal score fields.

## Results and reporting

`ResultStore` appends canonical JSONL outcomes attributed to task/sample/attempt and maintains derived task JSON views. Multiple attempts remain in history; statistics select the latest persisted outcome for each `(task_id, sample_index)`, never the best score. Result records include the response, score, status, trajectories, metadata, and references to larger artifacts. Reports compute accuracy, mean score, Pass@k, Avg@k, completion/error counts, and per-category variants.

Registry state belongs to each capability, with shared mechanics in `alphadiana/_registry.py`; deferred built-in composition lives in `alphadiana/workflows/setup/components.py`. Low-level logprob conversion and entropy math live in `alphadiana/results/logprobs.py`. `results/statistics.py` owns latest-sample selection, reliability, and common run statistics; `analysis/export.py` projects those statistics into run reports and exports figures. Action-space reports live in `analysis/actions/action_space_report.py`. Public `ad.*` entry points remain; old internal module paths migrate according to the [import map](../../alphadiana/analysis/README.md).

For module ownership, see the [analysis map](../../alphadiana/analysis/README.md). The [operator workflow map](../../scripts/README.md) covers setup and validation. Diana owns application services under [`alphadiana/services/`](../../alphadiana/services/). Core GUI owns presentation and transport. The [dashboard guide](../workspaces/dashboard.md) describes the supported provider and application.

## Terminology

- **Dashboard UI**: the independently installed Core GUI application.
- **live status file**: `status/dashboard.txt` written during a run.
- **Observability & Proxies**: this documentation area, not a dashboard.

## Next steps

- [Integration interfaces](../public-interfaces.md) — versioned Core, Apollo, and Hebe contracts.
- [Command provider API](command-api.md) — entry points used by the Core CLI.
- [Engine & Runner](./engine-and-runner.md) — lifecycle, concurrency, and checkpointing.
- [Registries](./registries.md) — the complete live component inventory.
- [Sandboxes & Isolation](./sandboxes.md) — session contracts and backend boundaries.
- [Scoring & Results](./scoring-and-results.md) — validity, storage, metrics, and sharing precautions.
- [Observability & Proxies](./observability.md) — proxy capture and trajectory preservation.

## Reading and maintaining this section

- Use the ownership and dependency descriptions when locating a change. Keep application policy with Diana and reusable mechanisms with Core.
- Update affected module READMEs and public-interface references when an ownership boundary changes.
- Keep detailed procedures at one canonical owner. Update local links and anchors together when moving or renaming content.
- Check selected public-source links with the [release document audit](../development/release-documents.md); navigation alone does not define package contents.

Parent guide: [AlphaDiana documentation](../README.md).
