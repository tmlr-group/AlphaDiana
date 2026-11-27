# Service behavior tests

Evaluation tests cover job and sandbox lifecycle. Observations tests cover
durable stream indexing and run-index queries. Research tests cover
workspace operations and evidence delivery.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`evaluation/`](evaluation/README.md) | Check job admission, retries, cancellation, worker drain, dashboard imports and inspection. |
| [`observations/`](observations/README.md) | Check durable stream indexing, visibility reconciliation, committed live prefixes, checked pagination, and offline rebuilds. |
| [`research/`](research/README.md) | Check workspace operations, provenance, reports, experiment and observation lifecycle, governance and exports. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/services` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Unit tests by owner](../README.md).
