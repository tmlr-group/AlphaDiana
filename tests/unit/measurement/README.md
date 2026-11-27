# Measurement tests

Check measurement contracts, calibration, batching and the saved results
produced by measurement runs.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`test_measurement_batch.py`](test_measurement_batch.py) | Checks both arms repeats and invalid denominator; wrong dispatch or changing judge stops and preserves failure. |
| [`test_measurement_calibration.py`](test_measurement_calibration.py) | Checks manifest roundtrip binds labels selection and dataset; multiple solver responses cannot leak one item across splits. |
| [`test_measurement_contracts.py`](test_measurement_contracts.py) | Checks request is immutable and round trips without private fields; request rejects unknown and protected nested fields. |
| [`test_measurement_dataset.py`](test_measurement_dataset.py) | Checks multiple choice format variants reuse diana normalization; builder aligns ids and problem text without leaking protected fields. |
| [`test_measurement_runtime.py`](test_measurement_runtime.py) | Checks direct dispatch uses admitted worker without source rescans; direct roundtrip uses same instructions and persists trace. |
| [`test_measurement_sandbox.py`](test_measurement_sandbox.py) | Checks tool server start failure closes listener; tool server authenticates exact python route and records calls. |
| [`test_measurement_scorer.py`](test_measurement_scorer.py) | Checks reference free scorer direct good preserves public solver context; reference free scorer invalid measurements have no score. |
| [`test_serving_workload.py`](test_serving_workload.py) | Checks failed streams do not improve success percentiles or throughput; real sse parser uses usage and requires terminal. |

## Running and maintaining this scope

- From the repository root, run `python -m pytest -q tests/unit/measurement` in the qualified development environment.

Parent guide: [Unit tests by owner](../README.md).
