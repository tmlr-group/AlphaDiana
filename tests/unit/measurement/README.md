# Measurement tests

Check measurement contracts, calibration, batching and the saved results
produced by measurement runs.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_measurement_batch.py`](test_measurement_batch.py) | 3 test functions covering both arms repeats and invalid denominator; wrong dispatch or changing judge stops and preserves failure. |
| [`test_measurement_calibration.py`](test_measurement_calibration.py) | 7 test functions covering manifest roundtrip binds labels selection and dataset; multiple solver responses cannot leak one item across splits. |
| [`test_measurement_contracts.py`](test_measurement_contracts.py) | 10 test functions covering request is immutable and round trips without private fields; request rejects unknown and protected nested fields. |
| [`test_measurement_dataset.py`](test_measurement_dataset.py) | 19 test functions covering multiple choice format variants reuse diana normalization; builder aligns ids and problem text without leaking protected fields. |
| [`test_measurement_runtime.py`](test_measurement_runtime.py) | 19 test functions covering direct dispatch uses admitted worker without source rescans; direct roundtrip uses same instructions and persists trace. |
| [`test_measurement_sandbox.py`](test_measurement_sandbox.py) | 10 test functions covering tool server start failure closes listener; tool server authenticates exact python route and records calls. |
| [`test_measurement_scorer.py`](test_measurement_scorer.py) | 4 test functions covering reference free scorer direct good preserves public solver context; reference free scorer invalid measurements have no score. |
| [`test_serving_workload.py`](test_serving_workload.py) | 10 test functions covering failed streams do not improve success percentiles or throughput; real sse parser uses usage and requires terminal. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/measurement` in the qualified development environment.
- Select a file or node ID for a smaller change. The file map above identifies the local coverage.
- Check each test's declared prerequisites. Optional provider, container, browser, model-checker, or native-runtime skips do not establish those external behaviors.
- The [validation guide](../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Unit tests by owner](../README.md).
