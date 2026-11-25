# Last persisted attempt proof

Lean proves selection of the last matching attempt and unique first-seen key
order. The driver produces a comparison receipt for the generated sequences
against Diana's selector.

- [`LatestAttempt.lean`](LatestAttempt.lean)
- [`check_latest_attempt.py`](check_latest_attempt.py)
- [`lean-toolchain`](lean-toolchain)
