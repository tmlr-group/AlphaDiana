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
| [`package_skill.py`](package_skill.py) | Skill Packager - Creates a distributable .skill file of a skill folder Usage: python utils/package_skill.py <path/to/skill-folder> [output-directory] Example: python utils/package_skill.py… |
| [`quick_validate.py`](quick_validate.py) | Quick validation script for skills - minimal version |
| [`run_eval.py`](run_eval.py) | Run trigger evaluation for a skill description. |
| [`run_loop.py`](run_loop.py) | Run the eval + improve loop until all pass or max iterations reached. |
| [`utils.py`](utils.py) | Shared utilities for skill-creator scripts. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Skill creation skill](../README.md).
