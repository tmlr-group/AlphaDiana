# Robotics result inspection

[robotics.py](robotics.py) groups primary and replacement attempts, separates
valid outcomes from infrastructure failures and official exclusions, and reports
success, graded scores and available process metrics. Missing measurements remain
missing. Import `alphadiana.results.inspection.robotics` for offline reports.

From the repository root, run:

```sh
python -m pytest -q tests/unit/integrations/test_robodojo_concurrency.py
```

The historical Apollo integration facade re-exports the same summary functions.

Parent guide: [Saved robotics evidence](../README.md).
