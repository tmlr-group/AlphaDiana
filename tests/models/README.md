# State models and model checks

The TLA+ job specification models admission, cancellation, drain and directory
ownership. Run the checker with TLC to verify the good model and produce the
early-release counterexample.

- [`evaluation_job.tla`](evaluation_job.tla)
- [`check_evaluation_job.py`](check_evaluation_job.py)
- [`early_release.cfg`](early_release.cfg)
