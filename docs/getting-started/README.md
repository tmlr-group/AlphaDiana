# Getting Started

This section gets you from a fresh checkout to a scored evaluation run: how to install AlphaDiana, run your first experiment, and recover when something goes wrong.

- [Installation](./installation.md) — set up the environment, install the package, and bring up the optional ROCK sandbox.
- [Offline Quickstart](offline-quick-start.md) — run a fixture, inspect its files and verify resume.
- [Quick Start](./quick-start.md) — validate a config and run your first Direct-LLM baseline end to end.
- [Python API](./python-api.md) — build the OpenCode image, compose a run, score it, and reopen saved evidence.
- [Single rollout](./single-rollout.md) — run controller-facing task executions.
- [Troubleshooting](./troubleshooting.md) — fixes for config-validation, sandbox, and result-validity issues.

- [Saved-run analysis](../analysis/saved-run-analysis.md) — measurements, model judgments and figure exports.
- [Configuration](../configuration/README.md) — component selection, defaults, overrides and resume controls.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`installation.md`](installation.md) | This page covers installing AlphaDiana, optionally bringing up the ROCK services required by selected sandboxed harnesses, and configuring the model provider for live evaluations. |
| [`offline-quick-start.md`](offline-quick-start.md) | Use the CLI profile for all steps below. |
| [`python-api.md`](python-api.md) | AlphaDiana's Python API uses the same component registries, configuration validator, Runner, session lifecycle, scoring, and result store as the CLI. |
| [`quick-start.md`](quick-start.md) | Use the CLI installation profile with an existing model endpoint and access to the selected AIME dataset. |
| [`single-rollout.md`](single-rollout.md) | `alphacore_cli.evaluation.single_rollout` runs exactly one task with one agent and prints a compact JSON result. |
| [`troubleshooting.md`](troubleshooting.md) | This page collects the most common failure modes when running AlphaDiana and the exact fix for each. |

## Reading and maintaining this section

- Read installation first to resolve artifact availability. Use the offline quickstart before configuring a live model or native harness.
- Choose Python API for composition and reopening, single-rollout for controllers, and saved-run analysis for offline measurements.
- Keep detailed procedures at one canonical owner. Update local links and anchors together when moving or renaming content.
- Check selected public-source links with the [release document audit](../development/release-documents.md); navigation alone does not define package contents.

Parent guide: [AlphaDiana documentation](../README.md).
