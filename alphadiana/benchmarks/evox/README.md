# Legacy SkyDiscover preparation entry points

The task-loading and verifier implementation lives in
[skydiscover/](../skydiscover/README.md). This package retains the documented
catalog API and ARC preparation command.

| Entry | Responsibility |
| --- | --- |
| [catalog.py](catalog.py) | Forward catalog imports to skydiscover.catalog. |
| [arc_catalog.py](arc_catalog.py) | Forward imports and module execution to skydiscover.arc_catalog. |

Use the canonical module for new ARC preparation commands:

```sh
python -m alphadiana.benchmarks.skydiscover.arc_catalog --help
```

The old alphadiana.benchmarks.evox.arc_catalog module command remains supported.
The evox_native and evox_problems configuration keys select the canonical
adapters. [Adapter layout tests](../../../tests/unit/benchmarks/test_task_adapter_layout.py)
check the retained entry points.

Parent guide: [Benchmark task contracts](../README.md).
