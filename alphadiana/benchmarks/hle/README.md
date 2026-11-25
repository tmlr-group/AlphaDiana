# Humanity's Last Exam benchmarks

- [benchmark.py](benchmark.py) loads `hle` tasks and keeps the answer and
  metadata for the configured scorer.
- [verified.py](verified.py) implements the `hle_verified` task loader and
  its answer-checking and judge policy. The original
  `alphadiana.benchmarks.hle_verified` import resolves to the same module.
