<!-- Diana repository directory guide -->

# Skill evaluation and packaging tools

These scripts validate, compare, report and package skill revisions. This is
part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`aggregate_benchmark.py`](aggregate_benchmark.py) | Aggregate individual run results into benchmark summary statistics. |
| [`generate_report.py`](generate_report.py) | Generate an HTML report from run_loop.py output. |
| [`improve_description.py`](improve_description.py) | Improve a skill description based on eval results. |
| [`package_skill.py`](package_skill.py) | Validate a skill folder and package it as a distributable `.skill` archive. |
| [`quick_validate.py`](quick_validate.py) | Quick validation script for skills - minimal version |
| [`run_eval.py`](run_eval.py) | Run trigger evaluation for a skill description. |
| [`run_loop.py`](run_loop.py) | Run the eval + improve loop until all pass or max iterations reached. |
| [`utils.py`](utils.py) | Shared utilities for skill-creator scripts. |

From the `skill-creator/` directory, package a skill with:

```bash
python scripts/package_skill.py /absolute/path/to/skill /absolute/output/directory
```

Parent guide: [Skill creation skill](../README.md).
