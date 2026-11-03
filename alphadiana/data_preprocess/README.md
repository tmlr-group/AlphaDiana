# Prepared dataset SDK

This package owns reproducible public/private dataset preparation, manifests,
and readers. It was migrated from AlphaApollo's prepared-data implementation for
issue 626. `core.py`, `io.py`, `prepare_aime.py`, and `prepare_custom_data.py`
retain their established APIs and schema versions. Existing
`ALPHAAPOLLO_DATA_DIR` and default storage locations remain readable unchanged.

Install `alphadiana[data]` for the SDK. JSON/JSONL operations do not import
datasets or Arrow; Parquet and Hub sources load their dependencies when used.
Importing this package does not load scorer, benchmark, harness, or execution
registries. File hashes use AlphaCore.

`read_prepared` joins private evaluator fields after checking both file digests.
`read_public_prepared` reads only manifest-verified public rows. Private files
can be absent. This is a data projection, not a filesystem sandbox: callers
must use an independently validated isolation profile for protected evaluation.

The `aime_prepared` benchmark consumes prepared rows, keeps Apollo's
`id → problem_idx → problem_id → source_record_id` priority, preserves the
manifest task UID, and requires integer gold in `[0, 999]`. The separate legacy
`aime` benchmark retains Diana's `problem_idx → id → row index` priority and
its existing `numeric` scorer recipes.

The migrated formal scorer is `integer_answer`, protocol
`apollo.integer_answer.v1`. It retains extraction followed by whole-value
integer equality, including unscoreable `None` verdicts. For example, raw
`0204` normalizes to 204 in the checker, but the legacy full-answer extraction
does not select a bare four-digit line. Explicit `{"answer":"0204"}` is selected.
These policies are preserved, not silently unified with the tolerant `numeric`
scorer. Constructed golden cases live in `tests/benchmarks/test_aime_protocols.py`.

## Additional migrated data families

`prepare_deep_search` owns BrowseComp, BrowseComp-ZH, GAIA, and xbench-ds public/
private preparation. `prepare_deep_research` and `prepare_deep_research_datasets`
own DeepResearch-Bench, DeepResearchGym, and DeepConsult preparation. Their
`grader_not_integrated` status remains unchanged; successful preparation does not
claim an official evaluator exists.

`math` owns independent public `MathTask` records, ALE-Bench archives/public
assets, AlgoTune catalog projection, and the HorizonMath public catalog and
reviewed qualification index. Catalog preparation never imports official task
implementations or online verifiers. Apollo still owns online solver/verifier
execution and Workflow recipe composition. Existing source revisions, content
digests, catalog ordering, and private-field exclusions remain unchanged.
