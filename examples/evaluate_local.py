"""Exercise public evaluation, resume and evidence APIs without a model service.

The deterministic subject is an explicit example fixture, not model acceptance.
Run this file with a non-editable Diana installation and an exclusive output path.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import alphadiana as ad
from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.benchmarks.registry import register_benchmark
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.harness.registry import register_agent


@register_benchmark("example_local_arithmetic")
class ArithmeticTasks(Benchmark):
    def load_tasks(self, config):
        return [BenchmarkTask("sum", "Return 2 + 3", "5")]


@register_agent("example_deterministic_subject")
class DeterministicSubject(Agent):
    calls = 0

    def setup(self, config):
        pass

    def solve(self, task, sandbox=None):
        type(self).calls += 1
        return AgentResponse("5", trajectory=[{"type": "answer", "content": "5"}])

    def teardown(self):
        pass


def run(output: Path) -> dict:
    output.mkdir(parents=True, exist_ok=False)
    runner = ad.runner(output_dir=str(output), run_id="local-example")
    components = dict(
        agent=ad.agent("example_deterministic_subject", version="example-1"),
        data=ad.dataset("example_local_arithmetic"),
        scorer=ad.scorer.create("numeric"),
    )
    before = DeterministicSubject.calls
    artifacts = runner.compute(**components)
    original = artifacts.path.read_bytes()
    runner.compute(**components)
    records = artifacts.records()
    assert len(records) == 1 and records[0]["correct"] is True
    assert records[0]["score_status"] == "valid_scored"
    assert DeterministicSubject.calls - before == 1, (
        "resume dispatched a duplicate task"
    )
    assert artifacts.path.read_bytes() == original, "resume changed completed evidence"
    result = {"records": 1, "correct": 1, "subject_calls": 1, "resume_unchanged": True}
    (output / "example-summary.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    print(json.dumps(run(parser.parse_args().output), sort_keys=True))
