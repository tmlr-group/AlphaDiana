# State models and model checks

The TLA+ job specification models admission, cancellation, drain and directory
ownership. Run the checker with TLC to verify the good model and produce the
early-release counterexample.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`check_evaluation_job.py`](check_evaluation_job.py) | Check the job model and require a counterexample for early lease release. |
| [`early_release.cfg`](early_release.cfg) | Model-checker settings for early release. |
| [`evaluation_job.cfg`](evaluation_job.cfg) | Model-checker settings for evaluation job. |
| [`evaluation_job.tla`](evaluation_job.tla) | TLA+ state model; use the local checker and configuration files. |

## Running and maintaining this scope

- Use the local Python driver with the documented TLC toolchain to check the job-state model and counterexample.
- A model-check result covers the modeled state machine. Production behavior is checked separately by the Python tests.
- Keep model constants, good/negative configurations, and expected counterexamples aligned.
- The [validation guide](../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Test ownership](../README.md).
