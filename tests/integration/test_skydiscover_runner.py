"""Real local isolation with constructed verifiers; no model/benchmark quality claim."""

import hashlib
import json
import os
import subprocess
import sys
from dataclasses import asdict

import pytest
import yaml

from alphadiana.benchmarks.skydiscover.catalog import _tree_digest
from alphadiana.workflows.single_rollout import run_single
from alphadiana.workflows.setup.components import AgentRegistry, BenchmarkRegistry
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.config.validator import ConfigValidator
from alphadiana.workflows.runner import Runner
from alphadiana.harness.base import Agent, AgentResponse


class PublicSourceAgent(Agent):
    name = "evox_public_source_fixture"
    seen = []

    def setup(self, config):
        self.source = config["source"]

    def solve(self, task, sandbox=None):
        public = json.dumps(asdict(task), sort_keys=True)
        assert "PRIVATE_GOLD_CANARY" not in public
        assert "native_task" not in task.metadata
        assert "evaluator_file" not in public and "source_repository" not in public
        assert task.ground_truth is None and task.attachments == {}
        self.seen.append(task.task_id)
        return AgentResponse(answer=self.source, raw_output=self.source)


AgentRegistry.register(PublicSourceAgent.name, PublicSourceAgent)


@pytest.fixture
def fixture_recipe(tmp_path):
    root = tmp_path / "upstream"
    root.mkdir()
    (root / ".gitignore").write_text("__pycache__/\n")
    task_root = root / "benchmark"
    task_root.mkdir()
    seed = task_root / "initial_program.py"
    seed.write_text("def run_packing():\n    return 0\n")
    evaluator = task_root / "evaluator.py"
    evaluator.write_text(
        "def run_with_timeout(program_path, timeout_seconds=5):\n"
        "    raise AssertionError('The transport must invoke only the isolated candidate')\n"
        "def evaluate(program_path):\n"
        "    try:\n"
        "        value = run_with_timeout(program_path)\n"
        "        return {'combined_score': float(value)/7, 'validity': 1}\n"
        "    except Exception as exc:\n"
        "        return {'combined_score': 0, 'validity': 0, 'error': str(exc)}\n"
    )
    secret = task_root / "private-gold.json"
    secret.write_text('{"gold": "PRIVATE_GOLD_CANARY"}')
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "-qm",
            "Constructed verifier",
        ],
        check=True,
    )
    revision = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
    ).strip()
    prompt = (
        "CONSTRUCTED transport fixture; return a complete run_packing implementation."
    )

    def sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    task = {
        "id": "constructed_evox",
        "source_repository": str(root),
        "source_revision": revision,
        "seed_file": str(seed),
        "seed_sha256": sha(seed),
        "public_prompt": prompt,
        "public_prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "evaluator_file": str(evaluator),
        "evaluator_sha256": sha(evaluator),
        "evaluator_tree": str(task_root),
        "evaluator_tree_sha256": _tree_digest(task_root),
        "helper_files": {},
        "helper_sha256": {},
        "evaluator_env": {},
        "dependency_requirements": [],
        "data_files": {str(secret): sha(secret)},
    }
    return {
        "run_id": "evox-fixture",
        "output_dir": str(tmp_path / "results"),
        "max_concurrent": 1,
        "num_samples": 1,
        "task_retries": 0,
        "agent": {
            "name": PublicSourceAgent.name,
            "version": "fixture-v1",
            "config": {"source": "def run_packing():\n    return 7\n"},
        },
        "benchmark": {
            "name": "evox_native",
            "config": {"task": task, "authority": "search"},
        },
        "scorer": {
            "name": "evox_native",
            "config": {
                "native": {
                    "python": sys.executable,
                    "timeout_seconds": 10,
                    "memory_mb": 512,
                }
            },
        },
    }


def save_recipe(tmp_path, data):
    path = tmp_path / "evaluation.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


native = pytest.mark.skipif(
    sys.platform != "darwin" and os.environ.get("ALPHADIANA_LINUX_INTEGRATION") != "1",
    reason="Requires macOS Seatbelt or opt-in Linux namespace/kernel integration",
)


@native
@pytest.mark.parametrize("entry", ["runner", "single_rollout", "python_api"])
@pytest.mark.parametrize("valid", [True, False])
def test_all_entries_preserve_public_boundary_original_scoring_and_cleanup(
    tmp_path,
    fixture_recipe,
    entry,
    valid,
):
    import alphadiana as ad

    data = fixture_recipe
    if not valid:
        data["agent"]["config"]["source"] = "def run_packing(:\n    syntax error\n"
    path = save_recipe(tmp_path, data)
    PublicSourceAgent.seen.clear()
    if entry == "single_rollout":
        result = run_single(str(path))
        assert result["status"] == "complete" and result["score"] == int(valid)
    elif entry == "python_api":
        artifacts = ad.runner(
            output_dir=data["output_dir"],
            run_id=data["run_id"],
            max_concurrent=1,
        ).compute(
            agent=ad.agent(
                PublicSourceAgent.name, version="fixture-v1", **data["agent"]["config"]
            ),
            data=ad.dataset("evox_native", **data["benchmark"]["config"]),
            scorer=ad.scorer.create("evox_native", **data["scorer"]["config"]),
        )
        assert artifacts.records()[0]["score"] == int(valid)
    else:
        execution = Runner(ExperimentConfig.from_yaml(str(path)))
        execution.setup()
        control = execution.scorer.runner.control_root
        try:
            execution.run()
            records = execution.result_store.load()
            assert records[0]["score_status"] == "valid_scored"
            assert records[0]["score"] == int(valid)
        finally:
            execution.teardown()
            execution.teardown()
        assert not control.exists()
    assert PublicSourceAgent.seen == ["evox_constructed_evox"]


def test_serial_requirement_is_enforced_before_agent_setup(
    fixture_recipe, tmp_path, monkeypatch
):
    data = fixture_recipe
    data["max_concurrent"] = 2
    config = ExperimentConfig.from_yaml(str(save_recipe(tmp_path, data)))
    assert any(
        "max_concurrent=1" in error for error in ConfigValidator().validate(config)
    )
    monkeypatch.setattr(
        PublicSourceAgent, "setup", lambda self, config: pytest.fail("Agent started")
    )
    with pytest.raises(ValueError, match="max_concurrent=1"):
        Runner(config).setup()


def test_native_builtins_import_without_hebe_or_scientific_runtime():
    code = """
import importlib.abc, sys
class Refuse(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, *args):
        if fullname.split('.')[0] in {'alphahebe','alphaapollo','psutil','numpy','scipy','pandas'}:
            raise AssertionError('Forbidden eager dependency: '+fullname)
sys.meta_path.insert(0, Refuse())
from alphadiana.workflows.setup.components import load_builtin_benchmarks, load_builtin_scorers, BenchmarkRegistry, ScorerRegistry
load_builtin_benchmarks()
load_builtin_scorers()
assert BenchmarkRegistry.get('evox_native')
assert ScorerRegistry.get('evox_native')
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", code], text=True, capture_output=True, timeout=30
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("single_task", [False, True])
def test_public_task_preserves_training_identity_without_private_metadata(
    fixture_recipe, single_task
):
    from alphadiana.workflows.single_rollout import _SingleTaskBenchmark
    from alphadiana.workflows.setup.components import load_builtin_benchmarks
    from alphadiana.workflows.runner import _bind_runtime_task
    from alphadiana.harness.capture.records import capture_config_from_dict

    load_builtin_benchmarks()
    benchmark = BenchmarkRegistry.get("evox_native")()
    task = benchmark.load_tasks(fixture_recipe["benchmark"]["config"])[0]
    task.metadata["private_canary"] = "PRIVATE_GOLD_CANARY"
    task.attachments["private.json"] = b"PRIVATE_GOLD_CANARY"
    source = _SingleTaskBenchmark(task, source=benchmark) if single_task else benchmark
    digest = "a" * 64
    training = {
        "round_id": "round-1",
        "task_ids": [task.task_id],
        "group_size": 2,
        "max_new_tokens": 3,
        "temperature": 1.0,
        "seed": 17,
        "policy_publication": "published-1",
        "policy": {
            "weights_digest": digest,
            "tokenizer_digest": digest,
            "chat_template_digest": digest,
        },
        "model_identity": {
            "model_name": "fixture-v1",
            "model_revision": "revision-1",
            "tokenizer_digest": digest,
            "chat_template_digest": digest,
        },
    }
    attempts = set()
    for sample_index in range(2):
        runtime_task = _bind_runtime_task(task, sample_index)
        projected = source.public_task(runtime_task)
        assert projected.metadata == {
            "sample_index": sample_index,
            "execution_id": runtime_task.metadata["execution_id"],
        }
        assert projected.ground_truth is None and projected.attachments == {}
        public = json.dumps(asdict(projected))
        assert "PRIVATE_GOLD_CANARY" not in public and "native_task" not in public
        capture = capture_config_from_dict(
            {**training, "sample_index": sample_index},
            task_id=projected.task_id,
            sample_index=projected.metadata.get("sample_index", 0),
            model_name="fixture-v1",
            attempt_id=projected.metadata.get("execution_id", "agent-fallback"),
        )
        assert capture.sample_index == sample_index
        assert capture.attempt_id == runtime_task.metadata["execution_id"]
        attempts.add(capture.attempt_id)
        projected.metadata["sample_index"] = 99
        assert runtime_task.metadata["sample_index"] == sample_index
    assert len(attempts) == 2
    assert "sample_index" not in task.metadata and "execution_id" not in task.metadata
    assert "native_task" in task.metadata and task.attachments


def test_single_task_view_keeps_benchmark_projection(fixture_recipe):
    from alphadiana.workflows.single_rollout import _SingleTaskBenchmark
    from alphadiana.workflows.setup.components import load_builtin_benchmarks

    load_builtin_benchmarks()
    benchmark = BenchmarkRegistry.get("evox_native")()
    task = benchmark.load_tasks(fixture_recipe["benchmark"]["config"])[0]
    projected = _SingleTaskBenchmark(task, source=benchmark).public_task(task)
    assert projected.ground_truth is None and projected.metadata == {}
    assert "PRIVATE_GOLD_CANARY" not in json.dumps(asdict(projected))


@native
def test_missing_candidate_dependency_prevents_model_invocation(
    tmp_path, fixture_recipe
):
    fixture_recipe["benchmark"]["config"]["task"]["dependency_requirements"] = [
        "diana-test-nonexistent-package>=1"
    ]
    PublicSourceAgent.seen.clear()
    path = save_recipe(tmp_path, fixture_recipe)
    with pytest.raises(ValueError, match="missing|required dependency"):
        run_single(str(path))
    assert PublicSourceAgent.seen == []


def test_original_task_refuses_unrelated_scorer_before_agent_setup(
    tmp_path, fixture_recipe, monkeypatch
):
    fixture_recipe["scorer"]["name"] = "exact_match"
    config = ExperimentConfig.from_yaml(str(save_recipe(tmp_path, fixture_recipe)))
    assert any("evox_native" in error for error in ConfigValidator().validate(config))
    monkeypatch.setattr(
        PublicSourceAgent, "setup", lambda *args: pytest.fail("Agent started")
    )
    with pytest.raises(ValueError, match="evox_native"):
        Runner(config).setup()


@native
def test_verifier_machinery_failure_is_not_a_training_reward(
    tmp_path, fixture_recipe, monkeypatch
):
    from alphadiana.benchmarks.skydiscover import scorer

    def fail(*args):
        raise RuntimeError("Constructed verifier machinery failure")

    monkeypatch.setattr(scorer, "_evaluate_original", fail)
    payload = run_single(str(save_recipe(tmp_path, fixture_recipe)))
    assert payload["status"] != "complete"
    assert payload["score_status"] != "valid_scored"
    assert payload["score"] is None and payload["correct"] is None


def test_saved_source_helper_refuses_a_spent_run_before_loading_source(tmp_path):
    from pathlib import Path

    spent = tmp_path / "used-v1.jsonl"
    spent.write_text("existing evidence\n")
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [
            sys.executable,
            str(root / "scripts/evaluate_evox_program.py"),
            "--catalog",
            str(tmp_path / "not-read.json"),
            "--task-id",
            "fixture",
            "--source",
            str(tmp_path / "not-read.py"),
            "--output",
            str(tmp_path),
            "--run-id",
            "used-v1",
        ],
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert result.returncode != 0 and "fresh run-id" in result.stderr
    assert spent.read_text() == "existing evidence\n"
