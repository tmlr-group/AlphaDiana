# PerturbHD contract fixtures

The candidate index, public tasks, split manifest and task contract are
versioned input records for preparation tests.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`candidate_index_v1.json`](candidate_index_v1.json) | JSON resource with `rows`, `schema_version`, `unit_id` fields. |
| [`public_tasks_v1.jsonl`](public_tasks_v1.jsonl) | Line-delimited public tasks v1 records; each line is an independently parsed input. |
| [`split_manifest_v1.json`](split_manifest_v1.json) | JSON resource with `dataset_id`, `environment_digest`, `evidence_source`, `generator_revision` fields. |
| [`task_contract_v1.json`](task_contract_v1.json) | JSON resource with `budget_fraction`, `candidate_index_digest`, `candidate_index_rows`, `candidate_order` fields. |

## Running and maintaining this scope

- These are test inputs. Keep constructed fixtures distinct from recorded-and-normalized inputs in the owning fixture description.
- Change a fixture with the consumer test that interprets it. Preserve task IDs, schemas, and assertions needed by that test.
- Use English fixture text. Unicode path and stream cases may use non-ASCII English words; they should retain their intended encoding boundary.
- Use [the parent test guide](../README.md) to locate executable consumers and prerequisites.
- The [validation guide](../../../../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [PerturbHD preparation tests](../README.md).
