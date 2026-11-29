"""Reference-free scorer integration through a real local model endpoint."""

from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

pytest.importorskip("openai")

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.benchmarks.registry import BenchmarkRegistry
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.runner import Runner
from alphadiana.harness.base import Agent, AgentResponse
from alphadiana.harness.registry import AgentRegistry
from alphadiana.scorer.registry import ScorerRegistry

from alphadiana.measurement.scorer import (
    InvalidMeasurementError,
    ReferenceFreeScorer,
)

IMAGE = "sha256:" + "a" * 64
REVISION = "b" * 40
PRIVATE_GOLD = "PRIVATE_GOLD_SHOULD_STAY_EVALUATOR_OWNED"
PRIVATE_SENTINEL = "PRIVATE_METADATA_SENTINEL_SHOULD_NOT_REACH_MODEL"
PROBLEM = "Original problem: decide whether the solver's answer is sound."
TRAJECTORY = [
    {
        "role": "assistant",
        "type": "message",
        "content": "Solver-visible reasoning is retained for the judge.",
    }
]
GOOD_OUTPUT = json.dumps(
    {
        "verdict": "correct",
        "rationale": "The solver response follows from the stated task.",
        "evidence": ["solver-visible reasoning"],
    }
)


@contextmanager
def model_server(mode: str = "good"):
    requests: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            if mode == "provider":
                payload = json.dumps(
                    {
                        "error": {
                            "message": "deterministic fixture provider failure",
                            "type": "server_error",
                        }
                    }
                ).encode()
                self.send_response(503)
            else:
                answer = GOOD_OUTPUT if mode == "good" else "not-json"
                payload = json.dumps(
                    {
                        "id": "measurement-fixture",
                        "object": "chat.completion",
                        "created": 0,
                        "model": body["model"],
                        "choices": [
                            {
                                "index": 0,
                                "finish_reason": "stop",
                                "message": {"role": "assistant", "content": answer},
                            }
                        ],
                        "usage": {
                            "prompt_tokens": 11,
                            "completion_tokens": 7,
                            "total_tokens": 18,
                        },
                    }
                ).encode()
                self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


class GroundTruthTrapTask:
    task_id = "trap-task"
    problem = PROBLEM
    metadata = {
        "item_id": "verified-item",
        "revision": REVISION,
        "answer_type": "exactMatch",
        "private_sentinel": PRIVATE_SENTINEL,
    }
    attachments: dict[str, bytes] = {}

    @property
    def ground_truth(self):
        raise AssertionError("ReferenceFreeScorer must never access task.ground_truth")


def scorer_config(
    endpoint: str,
    output: Path,
    *,
    model: str = "measurement-fixture",
    scope="calibration",
):
    return {
        "output_dir": str(output),
        "arm": "direct",
        "model": model,
        "api_base": endpoint,
        "image": IMAGE,
        "scope": scope,
        "reasoning": "high",
        "timeout_seconds": 20.0,
        "max_tokens": 128,
    }


def model_request(calls: list[dict]) -> tuple[dict, dict]:
    assert len(calls) == 1
    body = calls[0]
    assert len(body["messages"]) == 2
    return body, json.loads(body["messages"][1]["content"])


def persisted_row(output: Path) -> dict:
    rows = list(output.rglob("judgment.jsonl"))
    assert len(rows) == 1
    return json.loads(rows[0].read_text().splitlines()[0])


def assert_public_request(body: dict, request: dict, *, scope: str) -> None:
    encoded = json.dumps(body, sort_keys=True)
    assert PRIVATE_GOLD not in encoded
    assert PRIVATE_SENTINEL not in encoded
    assert set(request) == {
        "problem",
        "solver_final_answer",
        "solver_trajectory",
        "answer_type",
        "attachment_refs",
    }
    assert request["problem"] == PROBLEM
    assert request["solver_trajectory"] == TRAJECTORY
    assert request["solver_final_answer"] == "solver answer"
    assert request["answer_type"] == "exactMatch"
    assert request["attachment_refs"] == []
    assert "scope" not in request
    assert "dataset_revision" not in request
    assert "solver_record_digest" not in request
    assert scope in {"calibration", "development"}


def test_reference_free_scorer_direct_good_preserves_public_solver_context(tmp_path):
    with model_server() as (endpoint, calls):
        scorer = ReferenceFreeScorer()
        scorer.setup(scorer_config(endpoint, tmp_path / "good"))
        response = AgentResponse(answer="solver answer", trajectory=TRAJECTORY.copy())
        score = scorer.score(GroundTruthTrapTask(), response)

    assert score.correct is True and score.score == 1.0
    assert score.expected is None
    body, request = model_request(calls)
    assert_public_request(body, request, scope="calibration")
    measurement = response.metadata["reference_free_measurement"]
    assert measurement["valid"] is True and measurement["verdict"] == "correct"
    row = persisted_row(tmp_path / "good")
    assert row["correct"] is True and row["score"] == 1.0
    assert row["ground_truth"] == ""


@pytest.mark.parametrize(
    ("mode", "reason"),
    [("invalid", "parse_failure"), ("provider", "provider_error")],
)
def test_reference_free_scorer_invalid_measurements_have_no_score(tmp_path, mode, reason):
    output = tmp_path / mode
    with model_server(mode) as (endpoint, calls):
        scorer = ReferenceFreeScorer()
        scorer.setup(scorer_config(endpoint, output))
        response = AgentResponse(answer="solver answer", trajectory=TRAJECTORY.copy())
        with pytest.raises(InvalidMeasurementError) as raised:
            scorer.score(GroundTruthTrapTask(), response)

    assert raised.value.reason == reason
    body, request = model_request(calls)
    assert_public_request(body, request, scope="calibration")
    measurement = response.metadata["reference_free_measurement"]
    assert measurement["valid"] is False
    assert measurement["verdict"] is None
    assert measurement["invalid_reason"] == reason
    row = persisted_row(output)
    assert row["correct"] is None and row["score"] is None


FIXTURE_BENCHMARK = "reference_free_fixture_benchmark"
FIXTURE_AGENT = "reference_free_fixture_agent"


class FixtureBenchmark(Benchmark):
    name = FIXTURE_BENCHMARK

    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        return [
            BenchmarkTask(
                "runner-task",
                PROBLEM,
                PRIVATE_GOLD,
                {
                    "item_id": "runner-item",
                    "revision": REVISION,
                    "answer_type": "exactMatch",
                    "private_sentinel": PRIVATE_SENTINEL,
                },
            )
        ]


class FixtureAgent(Agent):
    name = FIXTURE_AGENT
    version = "fixture-v1"

    def setup(self, config: dict) -> None:
        self.config = dict(config)

    def solve(self, task: BenchmarkTask, sandbox=None) -> AgentResponse:
        return AgentResponse(answer="solver answer", trajectory=TRAJECTORY.copy())

    def teardown(self) -> None:
        pass


BenchmarkRegistry.register(FIXTURE_BENCHMARK, FixtureBenchmark)
AgentRegistry.register(FIXTURE_AGENT, FixtureAgent)


def test_reference_free_scorer_is_registered_and_runs_through_diana_runner(
    tmp_path,
):
    assert ScorerRegistry.get("reference_free_measurement") is ReferenceFreeScorer
    with model_server() as (endpoint, calls):
        config = ExperimentConfig(
            agent_name=FIXTURE_AGENT,
            agent_version="fixture-v1",
            benchmark_name=FIXTURE_BENCHMARK,
            scorer_name="reference_free_measurement",
            run_id="runner-run",
            agent_config={},
            benchmark_config={},
            scorer_config=scorer_config(
                endpoint,
                tmp_path / "scorer-private",
                scope="development",
            ),
            output_dir=str(tmp_path / "runner-output"),
            task_retries=0,
        )
        runner = Runner(config)
        try:
            runner.setup()
            summary = runner.run()
        finally:
            runner.teardown()

    assert summary.accuracy == 1.0
    assert len(calls) == 1
    body, request = model_request(calls)
    assert_public_request(body, request, scope="development")
    output = tmp_path / "runner-output"
    result_rows = list((output / "runner-run.jsonl").read_text().splitlines())
    assert len(result_rows) == 1
    row = json.loads(result_rows[0])
    assert row["correct"] is True and row["score"] == 1.0
    assert row["problem"] == PROBLEM
    assert row["ground_truth"] == PRIVATE_GOLD
    assert row["task_metadata"]["private_sentinel"] == PRIVATE_SENTINEL
    assert (output / "runner-run" / "run_manifest.json").exists()
    measurement = row["metadata"]["reference_free_measurement"]
    private_row = persisted_row(tmp_path / "scorer-private")
    trace = (
        tmp_path
        / "scorer-private"
        / measurement["execution_id"]
        / "judgment"
        / "artifacts"
        / private_row["artifact_manifest"]["files"]["normalized_trace"]
    )
    assert Path(measurement["trace_ref"]) == trace
    assert trace.is_file()


@pytest.mark.parametrize(
    ("mode", "reason", "error_type"),
    [
        ("invalid", "parse_failure", "measurement_scorer_error"),
        ("provider", "provider_error", "measurement_provider_error"),
    ],
)
def test_reference_free_scorer_runner_persists_invalid_measurement_evidence(
    tmp_path,
    mode,
    reason,
    error_type,
):
    """Runner records scorer failures without manufacturing a score."""
    scorer_output = tmp_path / "scorer-private"
    runner_output = tmp_path / "runner-output"
    with model_server(mode) as (endpoint, calls):
        config = ExperimentConfig(
            agent_name=FIXTURE_AGENT,
            agent_version="fixture-v1",
            benchmark_name=FIXTURE_BENCHMARK,
            scorer_name="reference_free_measurement",
            run_id="runner-invalid-run",
            agent_config={},
            benchmark_config={},
            scorer_config=scorer_config(
                endpoint,
                scorer_output,
                scope="development",
            ),
            output_dir=str(runner_output),
            task_retries=0,
        )
        runner = Runner(config)
        try:
            runner.setup()
            summary = runner.run()
        finally:
            runner.teardown()

    assert summary.completed == 0
    assert summary.failed == 1
    assert summary.error_distribution[error_type] == 1
    assert len(calls) == 1
    body, request = model_request(calls)
    assert_public_request(body, request, scope="development")

    result_rows = list((runner_output / "runner-invalid-run.jsonl").read_text().splitlines())
    assert len(result_rows) == 1
    row = json.loads(result_rows[0])
    assert row["correct"] is None and row["score"] is None
    assert row["error"]["error_type"] == error_type
    assert row["problem"] == PROBLEM
    assert row["ground_truth"] == PRIVATE_GOLD
    assert row["task_metadata"]["private_sentinel"] == PRIVATE_SENTINEL
    measurement = row["metadata"]["reference_free_measurement"]
    assert measurement["valid"] is False
    assert measurement["verdict"] is None
    assert measurement["invalid_reason"] == reason

    private_row = persisted_row(scorer_output)
    assert private_row["correct"] is None and private_row["score"] is None
    result_files = list(scorer_output.rglob("result.json"))
    assert len(result_files) == 1
    persisted_measurement = json.loads(result_files[0].read_text())
    assert persisted_measurement["valid"] is False
    assert persisted_measurement["invalid_reason"] == reason

@pytest.mark.parametrize("sample_index", [None, 0, 1, 7])
def test_measurement_preserves_runner_sample_identity(tmp_path, sample_index):
    from alphadiana.workflows.runner import _bind_runtime_task, _strip_lifecycle_metadata

    task = FixtureBenchmark().load_tasks({})[0]
    if sample_index is not None:
        task = _strip_lifecycle_metadata(_bind_runtime_task(task, sample_index))
    output = tmp_path / "measurement"
    with model_server() as (endpoint, calls):
        scorer = ReferenceFreeScorer()
        scorer.setup(scorer_config(endpoint, output))
        response = AgentResponse(answer="solver answer", trajectory=TRAJECTORY.copy())
        score = scorer.score(task, response)

    expected_id = f"runner-item:{sample_index or 0}"
    measurement = response.metadata["reference_free_measurement"]
    assert measurement["sample_id"] == expected_id
    assert score.metadata["reference_free_measurement"]["sample_id"] == expected_id
    assert score.correct is True and score.score == 1.0
    result_path = output / measurement["execution_id"] / "result.json"
    assert json.loads(result_path.read_text())["sample_id"] == expected_id
    assert persisted_row(output)["task_metadata"]["sample_id"] == expected_id
    body, request = model_request(calls)
    assert_public_request(body, request, scope="calibration")


def test_measurement_runner_retains_independent_sample_ids(tmp_path):
    output = tmp_path / "runner"
    private = tmp_path / "measurement"
    with model_server() as (endpoint, calls):
        runner = Runner(ExperimentConfig(
            agent_name=FIXTURE_AGENT, agent_version="fixture-v1",
            benchmark_name=FIXTURE_BENCHMARK,
            scorer_name="reference_free_measurement", run_id="multi-sample",
            scorer_config=scorer_config(endpoint, private),
            output_dir=str(output), num_samples=8, task_retries=0,
        ))
        try:
            runner.setup()
            summary = runner.run()
        finally:
            runner.teardown()

    rows = [json.loads(line) for line in (output / "multi-sample.jsonl").read_text().splitlines()]
    assert summary.accuracy == 1.0
    assert len(rows) == len(calls) == 8
    assert {row["sample_index"] for row in rows} == set(range(8))
    execution_ids = set()
    for row in rows:
        measurement = row["metadata"]["reference_free_measurement"]
        assert measurement["sample_id"] == f"runner-item:{row['sample_index']}"
        assert row["correct"] is True and row["score"] == 1.0
        execution_ids.add(measurement["execution_id"])
        result_path = private / measurement["execution_id"] / "result.json"
        assert json.loads(result_path.read_text())["sample_id"] == measurement["sample_id"]
    assert len(execution_ids) == 8
    assert len(list(private.rglob("judgment.jsonl"))) == 8
