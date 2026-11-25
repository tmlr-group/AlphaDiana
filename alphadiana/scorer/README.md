# Evaluation scorers

Scorers convert candidate output to scores and reasons under a declared
contract. The registry selects implementations by the scorer key declared in a run.

- [Bio scoring contracts](../../extensions/bio/src/alphadiana_bio/_diana/scorer/bio/README.md)
- [Robotics episode scorer](../../extensions/robotics/src/alphadiana_robotics/_diana/scorer/README.md)
- [`answer_candidates.py`](answer_candidates.py) extracts candidates from free-form
  responses and normalizes values for the runner and its scorers. The published
  import `alphadiana.scorer.answers` points to this module.
- [`exact_match.py`](exact_match.py) scores runner answers using math and choice
  normalization. The formal registry's [`exact_match`](formal/exact.py) checks
  prepared text answers after stripping presentation wrappers.
- [`formal`](formal/)
- [`math`](math/)
