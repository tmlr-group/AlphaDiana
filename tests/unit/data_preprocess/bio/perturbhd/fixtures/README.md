# PerturbHD contract fixtures

The candidate index, public tasks, split manifest and task contract are
versioned input records for preparation tests.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`candidate_index_v1.json`](candidate_index_v1.json) | Constructed version-1 candidate ordering used by PerturbHD contract and digest tests. |
| [`public_tasks_v1.jsonl`](public_tasks_v1.jsonl) | Line-delimited public tasks v1 records; each line is an independently parsed input. |
| [`split_manifest_v1.json`](split_manifest_v1.json) | Constructed version-1 dataset/split bindings for PerturbHD manifest validation. |
| [`task_contract_v1.json`](task_contract_v1.json) | Constructed version-1 task budget, candidate-order, and evaluator binding for contract validation. |

Parent guide: [PerturbHD preparation tests](../README.md).
