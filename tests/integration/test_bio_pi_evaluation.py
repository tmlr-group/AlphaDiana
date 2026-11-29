"""Full PerturbHD -> real Pi -> Apollo MCP -> scorer -> saved report on toy data."""

import json
import os
import sys
import threading
from contextlib import contextmanager
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from alphadiana.benchmarks.bio.score_artifact import (
    BioMethod,
    CandidateScore,
    CandidateScores,
)
from alphadiana.benchmarks.perturbhd.benchmark import PerturbHDBenchmark
from alphadiana.testing.bio_pi_fixture import agent_config, create_fixture, run_fixture
from alphadiana.workflows.config.experiment_config import ExperimentConfig
from alphadiana.workflows.config.validator import ConfigValidator


def scored_fixture_reference(fixture):
    """Capture known private fixture values separately from result records."""
    from uuid import uuid4

    path = fixture["root"] / "private" / (uuid4().hex + ".json")
    path.write_bytes((fixture["root"] / "private/labels.json").read_bytes())
    return str(path)


def answer(fixture):
    public = fixture["public"]
    return CandidateScores(
        task_digest=public.digest,
        candidate_ids=public.candidate_ids,
        target_ids=public.target_ids,
        method=BioMethod(kind="agent", name="pi", source_revision="pi-mcp-v1"),
        scores=tuple(
            CandidateScore(pert=c, pheno=t, hit_score=fixture["effects"][c])
            for c, t in public.evaluation_index
        ),
    ).model_dump(mode="json")


def test_manifest_grants_reach_only_the_public_projection(tmp_path):
    fixture = create_fixture(tmp_path / "fixture")
    benchmark = PerturbHDBenchmark()
    private = benchmark.load_tasks({"manifest": fixture["manifest"]})[0]
    public = benchmark.public_task(private)
    assert public.metadata == {"mcp_tool_grants": ["state_predict"]}
    assert public.ground_truth is None
    problem = json.loads(public.problem)
    assert problem["task_digest"] == fixture["public"].digest
    assert (
        problem["answer_schema"]["properties"]["protocol"]["const"]
        == "bio.candidate_scores.v1"
    )
    public.metadata["mcp_tool_grants"].clear()
    assert private.metadata["mcp_tool_grants"] == ["state_predict"]
    private.metadata["mcp_tool_grants"] = ["artifact_get"]
    assert benchmark.public_task(private).metadata["mcp_tool_grants"] == [
        "state_predict"
    ]
    declared = problem["answer_schema"]["properties"]["method"]["properties"]
    assert all(declared[k]["const"] == v for k, v in problem["expected_method"].items())
    assert "bio_manifest" not in json.dumps(asdict(public))
    assert "BIO_PI_PRIVATE_LABEL_CANARY" not in json.dumps(asdict(public))


def test_duplicate_manifest_grants_are_rejected(tmp_path):
    from alphadiana.workflows.bio_example import write_json

    fixture = create_fixture(tmp_path / "fixture")
    path = fixture["root"] / "manifest.json"
    raw = json.loads(path.read_text())
    raw["tasks"][0]["mcp_tool_grants"] *= 2
    with pytest.raises(ValueError, match="invalid Bio manifest"):
        PerturbHDBenchmark().load_tasks({"manifest": write_json(path, raw)})


def test_task_answer_schema_rejects_train_ids_and_missing_scores(tmp_path):
    jsonschema = pytest.importorskip("jsonschema")
    fixture = create_fixture(tmp_path / "fixture")
    task = PerturbHDBenchmark().load_tasks({"manifest": fixture["manifest"]})[0]
    schema = json.loads(task.problem)["answer_schema"]
    value = answer(fixture)
    # The live model once copied the public TRAIN example ID into every row.
    jsonschema.validate(value, schema)
    for row in value["scores"]:
        row["pert"] = "TRAIN_A"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(value, schema)
    value = answer(fixture)
    value["scores"].pop()
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(value, schema)


@pytest.mark.parametrize("allowed", [None, [], ["artifact_get"]])
def test_missing_operator_capabilities_fail_before_agent_start(tmp_path, allowed):
    fixture = create_fixture(tmp_path / "fixture")
    config = SimpleNamespace(
        scorer_name="perturbhd",
        agent_name="pi",
        agent_version="pi-mcp-v1",
        agent_config={} if allowed is None else {"tool_session": {"tool_ids": allowed}},
        benchmark_config={"manifest": fixture["manifest"]},
        output_dir=str(tmp_path),
        run_id="never-started",
        num_samples=1,
        task_retries=0,
        redo_all=False,
    )
    errors = PerturbHDBenchmark.validate_experiment_config(config)
    assert any(
        ("operator tool_session" if allowed is None else "explicitly grant") in e
        for e in errors
    )
    assert not (fixture["root"] / "predictor-calls.jsonl").exists()


def test_agent_cannot_submit_scores_without_successful_task_evidence(tmp_path):
    from alphadiana.benchmarks.perturbhd.scorer import PerturbHDScorer
    from alphadiana.harness.base import AgentResponse

    fixture = create_fixture(tmp_path / "fixture")
    task = PerturbHDBenchmark().load_tasks({"manifest": fixture["manifest"]})[0]
    scorer = PerturbHDScorer()
    scorer.setup({"allow_constructed_fixtures": True})
    response = AgentResponse(answer=json.dumps(answer(fixture)))
    with pytest.raises(ValueError, match="completed task-bound MCP session"):
        scorer.score(task, response)


def test_agent_version_change_refuses_cached_bio_results(tmp_path):
    from alphadiana.harness.direct_bio.agent import DirectBioAgent

    fixture = create_fixture(tmp_path / "fixture")
    options = {"mode": "train_mean"}
    agent = DirectBioAgent()
    agent.setup(options)
    output = tmp_path / "output"
    previous = output / "saved" / "run_manifest.json"
    previous.parent.mkdir(parents=True)
    previous.write_text(
        json.dumps(
            {
                "benchmark_name": "perturbhd",
                "agent_name": "direct_bio",
                "agent_version": "revision-1",
                "agent_identity": agent.execution_identity(),
                "task_metadata_by_id": {
                    fixture["public"].unit_id: {"bio_manifest": fixture["manifest"]}
                },
            }
        )
    )
    config = ExperimentConfig(
        benchmark_name="perturbhd",
        scorer_name="perturbhd",
        agent_name="direct_bio",
        agent_version="revision-2",
        agent_config=options,
        benchmark_config={"manifest": fixture["manifest"]},
        output_dir=str(output),
        run_id="saved",
        num_samples=1,
        task_retries=0,
        redo_all=False,
    )
    assert any(
        "agent name or version changed" in e for e in ConfigValidator().validate(config)
    )

    # The direct Runner API does not first pass through ConfigValidator.
    from alphadiana.workflows.runner import Runner

    with pytest.raises(ValueError, match="agent name or version changed"):
        Runner(config).setup()


def test_pi_resume_requires_original_model_and_manifest(tmp_path):
    from dataclasses import replace

    from alphadiana.harness.pi.agent import PiAgent

    fixture = create_fixture(tmp_path / "fixture", grants=())
    output = tmp_path / "output"
    previous = output / "saved" / "run_manifest.json"
    previous.parent.mkdir(parents=True)
    config = ExperimentConfig(
        benchmark_name="perturbhd",
        scorer_name="perturbhd",
        agent_name="pi",
        agent_version="pi-mcp-v1",
        agent_config={
            "image": "sha256:" + "a" * 64,
            "model": "fixture",
            "api_base": "http://fixture.invalid/v1",
        },
        benchmark_config={"manifest": fixture["manifest"]},
        output_dir=str(output),
        run_id="saved",
        task_retries=0,
    )
    saved = {
        "benchmark_name": "perturbhd",
        "agent_name": config.agent_name,
        "agent_version": config.agent_version,
        "agent_identity": PiAgent.configuration_identity(config.agent_config),
        "task_metadata_by_id": {
            fixture["public"].unit_id: {"bio_manifest": fixture["manifest"]}
        },
    }
    previous.write_text(json.dumps(saved))
    validator = ConfigValidator()
    assert validator.validate(config) == []
    changed_model = replace(
        config, agent_config={**config.agent_config, "model": "different-model"}
    )
    assert any(
        "Pi model or tool configuration changed" in e
        for e in validator.validate(changed_model)
    )

    saved["task_metadata_by_id"][fixture["public"].unit_id] = {
        "bio_manifest": {"sha256": "sha256:" + "0" * 64}
    }
    previous.write_text(json.dumps(saved))
    assert any("PerturbHD manifest changed" in e for e in validator.validate(config))


def test_pi_session_cannot_change_its_declared_method_to_the_baseline(tmp_path):
    from alphadiana.benchmarks.bio.score_artifact import train_mean_scores
    from alphadiana.benchmarks.perturbhd.scorer import PerturbHDScorer
    from alphadiana.harness.base import AgentResponse

    fixture = create_fixture(tmp_path / "fixture")
    task = PerturbHDBenchmark().load_tasks({"manifest": fixture["manifest"]})[0]
    scorer = PerturbHDScorer()
    scorer.setup({"allow_constructed_fixtures": True})
    response = AgentResponse(
        answer=train_mean_scores(fixture["public"]).model_dump_json(),
        metadata={"mcp_tool_session": {}},
    )
    with pytest.raises(ValueError, match="admitted method identity"):
        scorer.score(task, response)


def test_protected_state_tools_require_precheck_before_runtime_start(
    tmp_path, monkeypatch
):
    from alphadiana.benchmarks.bio.manifest import BioManifestTask
    from alphadiana.benchmarks.perturbhd.scorer import PerturbHDScorer

    fixture = create_fixture(tmp_path / "fixture")
    entry = BioManifestTask(
        public=fixture["public"],
        evaluator={
            "kind": "protected",
            "freeze_root": "unused",
            "ledger_root": "unused",
        },
        mcp_tool_grants=("state_predict",),
        agent_method={"kind": "agent", "name": "pi", "source_revision": "pi-mcp-v1"},
    )
    monkeypatch.setattr(
        "alphadiana.benchmarks.bio.manifest.task_context",
        lambda task: SimpleNamespace(entry=entry),
    )
    monkeypatch.setattr(
        PerturbHDScorer,
        "_protected_evaluator",
        lambda *a: pytest.fail("must not start evaluator"),
    )
    with pytest.raises(ValueError, match="require the saved readout precheck"):
        PerturbHDScorer().validate_task(None)


@contextmanager
def model_server(fixture, *, invalid_answer=False):
    requests = []
    grants = fixture["grants"]

    def tool_payload(message):
        payload = message["content"]
        if isinstance(payload, list):
            payload = "\n".join(b.get("text", "") for b in payload)
        payload = json.loads(payload)
        return json.loads(payload["stdout"]) if "stdout" in payload else payload

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(request)
            # vLLM rejects the empty list Pi emits after reserving final delivery.
            if request.get("tools") == []:
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(
                    b'{"error":{"message":"tools must not be an empty array"}}'
                )
                return
            results = [m for m in request["messages"] if m.get("role") == "tool"]
            message = {"role": "assistant"}
            if len(results) < len(grants):
                name = grants[len(results)]
                arguments = {"candidate_ids": list(fixture["public"].candidate_ids)}
                if results:
                    body = tool_payload(results[-1])
                    key = (
                        "response_artifact_id"
                        if name == "response_analyze"
                        else "analysis_artifact_id"
                    )
                    arguments = {key: body["artifact"]["id"]}
                message.update(
                    content=None,
                    tool_calls=[
                        {
                            "id": "bio-call-" + str(len(results)),
                            "index": 0,
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": json.dumps(arguments),
                            },
                        }
                    ],
                )
                finish = "tool_calls"
            else:
                value = answer(fixture)
                if invalid_answer != "backend":
                    evidence = tool_payload(results[-1])["result"]
                    effects = evidence.get("scores", evidence.get("effects"))
                    for row in value["scores"]:
                        row["hit_score"] = effects[row["pert"]]
                if invalid_answer == "order":
                    value["scores"].reverse()
                elif invalid_answer == "method":
                    value["method"]["name"] = "wrong-method"
                elif invalid_answer == "train_ids":
                    for row in value["scores"]:
                        row["pert"] = "TRAIN_A"
                message["content"] = json.dumps(value)
                finish = "stop"
            usage = {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20}
            chunks = [
                {
                    "id": "fixture",
                    "object": "chat.completion.chunk",
                    "created": 1,
                    "model": request["model"],
                    "choices": [{"index": 0, "delta": delta, "finish_reason": reason}],
                    "usage": usage if reason else None,
                }
                for delta, reason in ((message, None), ({}, finish))
            ]
            body = (
                "".join("data: " + json.dumps(c) + "\n\n" for c in chunks)
                + "data: [DONE]\n\n"
            )
            data = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.skipif(
    sys.platform != "linux" or not os.environ.get("ALPHADIANA_PI_BIN"),
    reason="Requires Linux process ownership and real Pi",
)
@pytest.mark.parametrize(
    "invalid_answer", [False, "order", "method", "backend", "train_ids"]
)
def test_real_runner_apollo_tools_scores_and_report(tmp_path, invalid_answer):
    pytest.importorskip("alphaapollo")
    pytest.importorskip("mcp")
    grants = (
        ("state_predict",)
        if invalid_answer == "backend"
        else ("state_predict", "response_analyze", "effect_to_hit_rank")
    )
    fixture = create_fixture(
        tmp_path / "fixture", grants=grants, fail_prediction=invalid_answer == "backend"
    )
    with model_server(fixture, invalid_answer=invalid_answer) as (url, requests):
        config = agent_config(
            fixture,
            pi_bin=os.environ["ALPHADIANA_PI_BIN"],
            process_root=tmp_path / "process-root",
            api_base=url,
            model="fixture",
        )
        if invalid_answer:
            with pytest.raises(RuntimeError, match="Strict report failed"):
                run_fixture(fixture, config)
        else:
            artifacts = run_fixture(fixture, config)
    from alphadiana.analysis.export import ReportGenerator
    from alphadiana.results.artifacts import Artifacts

    artifacts = Artifacts(fixture["root"] / "results/bio-pi-flow.jsonl")
    row = artifacts.records()[0]
    if invalid_answer:
        assert row["score_status"] != "valid_scored" and row["score"] is None
        expected = {
            "order": "ordered frozen index",
            "method": "admitted method identity",
            "backend": "successful evidence calls",
            "train_ids": "ordered frozen index",
        }[invalid_answer]
        assert expected in json.dumps(row.get("error", {}))
    else:
        assert row["score_status"] == "valid_scored" and row["correct"] is None
        assert row["score"] == 1.0
        receipt = row["metadata"]["mcp_tool_session"]
        assert receipt["actual_calls"] == receipt["successful_calls"] == 3
        assert [c["name"] for c in receipt["calls"]] == fixture["grants"]
        assert receipt["status"] == "closed"
        report = ReportGenerator().generate(artifacts.store)
        assert report.accuracy is None
        assert report.benchmark_metrics["recall_at_budget"]["count"] == 1
        assert "recall_at_budget" in ReportGenerator().to_markdown(report)
        changed = ExperimentConfig(
            benchmark_name="perturbhd",
            scorer_name="perturbhd",
            agent_name="pi",
            agent_version="pi-mcp-v1",
            agent_config={**config, "model": "changed-deployment"},
            benchmark_config={"manifest": fixture["manifest"]},
            output_dir=str(fixture["root"] / "results"),
            run_id="bio-pi-flow",
            num_samples=1,
            task_retries=0,
            redo_all=False,
        )
        assert any(
            "model or tool configuration changed" in e
            for e in ConfigValidator().validate(changed)
        )
    assert len(requests) == len(grants) + 1
    assert (
        len((fixture["root"] / "predictor-calls.jsonl").read_text().splitlines()) == 1
    )
    assert "BIO_PI_PRIVATE_LABEL_CANARY" not in json.dumps(requests)
    assert "BIO_PI_PRIVATE_LABEL_CANARY" not in json.dumps(row)


@pytest.mark.parametrize("manifest_state", ["absent", "missing_task", "matched"])
def test_cached_bio_scores_require_the_original_task_identity(tmp_path, manifest_state):
    from alphadiana.harness.direct_bio.agent import DirectBioAgent
    from alphadiana.workflows.runner import Runner

    fixture = create_fixture(tmp_path / "fixture")
    task_id = fixture["public"].unit_id
    output = tmp_path / "output"
    output.mkdir()
    config = ExperimentConfig(
        benchmark_name="perturbhd",
        scorer_name="perturbhd",
        agent_name="direct_bio",
        agent_version="revision-1",
        agent_config={"mode": "train_mean"},
        benchmark_config={"manifest": fixture["manifest"]},
        output_dir=str(output),
        run_id="saved",
        num_samples=1,
        task_retries=0,
    )
    agent = DirectBioAgent()
    agent.setup(config.agent_config)
    original_task = PerturbHDBenchmark().load_tasks(config.benchmark_config)[0]
    results = output / "saved.jsonl"
    results.write_text(
        json.dumps(
            {
                "task_id": task_id,
                "problem": original_task.problem,
                "task_metadata": original_task.metadata,
                "scorer_name": "perturbhd",
                "score_metadata": {
                    "fixture_label_reference": scored_fixture_reference(fixture)
                },
                "score": 1.0,
                "correct": True,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    previous = output / "saved" / "run_manifest.json"
    if manifest_state != "absent":
        previous.parent.mkdir()
        previous.write_text(
            json.dumps(
                {
                    "benchmark_name": "perturbhd",
                    "agent_name": config.agent_name,
                    "agent_version": config.agent_version,
                    "agent_identity": agent.execution_identity(),
                    "task_metadata_by_id": (
                        {task_id: {"bio_manifest": fixture["manifest"]}}
                        if manifest_state == "matched"
                        else {}
                    ),
                }
            ),
            encoding="utf-8",
        )
    before = previous.read_bytes() if previous.exists() else None
    runner = Runner(config)
    try:
        errors = ConfigValidator().validate(config)
        if manifest_state == "matched":
            assert errors == []
            runner.setup()
            assert runner.result_store.completed_task_ids(scorer_name="perturbhd") == {
                task_id
            }
        else:
            assert any(
                "cached scores lack original task identity" in item for item in errors
            )
            with pytest.raises(
                ValueError, match="cached scores lack original task identity"
            ):
                runner.setup()
    finally:
        runner.teardown()
    assert (previous.read_bytes() if previous.exists() else None) == before


def test_relative_manifest_paths_remain_bound_after_task_loading(tmp_path, monkeypatch):
    from pathlib import Path

    from alphadiana.benchmarks.bio.manifest import task_context

    fixture = create_fixture(tmp_path / "fixture")
    monkeypatch.chdir(fixture["root"])
    binding = {
        **fixture["manifest"],
        **{
            key: Path(fixture["manifest"][key]).name
            for key in ("path", "reference_path")
        },
    }
    task = PerturbHDBenchmark().load_tasks({"manifest": binding})[0]
    monkeypatch.chdir(tmp_path)
    assert task_context(task).entry.public == fixture["public"]
    assert all(
        Path(task.metadata["bio_manifest"][key]).is_absolute()
        for key in ("path", "reference_path")
    )


@pytest.mark.parametrize(
    "change", ["train_examples", "evaluator", "evaluator_inplace", "labels"]
)
def test_resume_rejects_newly_approved_content_with_unchanged_release_id(
    tmp_path, change
):
    from alphadiana.harness.base import AgentResponse
    from alphadiana.results.store import ResultStore
    from alphadiana.scorer.base import ScoreResult
    from alphadiana.workflows.bio_example import write_json

    fixture = create_fixture(tmp_path / "fixture", grants=())
    benchmark = PerturbHDBenchmark()
    task = benchmark.load_tasks({"manifest": fixture["manifest"]})[0]
    output = tmp_path / "results"
    store = ResultStore(output, "resume")
    store.append(
        task,
        AgentResponse(answer="constructed answer"),
        ScoreResult(
            True,
            1.0,
            None,
            None,
            metadata={"fixture_label_reference": scored_fixture_reference(fixture)},
        ),
    )
    # Use the stored framework record, including its original public definition.
    records = store.load()
    records[0]["scorer_name"] = "perturbhd"
    from pathlib import Path

    Path(store.path).write_text(json.dumps(records[0]) + "\n")
    config = SimpleNamespace(
        scorer_name="perturbhd",
        agent_name="direct_bio",
        agent_config={"mode": "train_mean"},
        benchmark_config={"manifest": fixture["manifest"]},
        output_dir=output,
        run_id="resume",
        num_samples=1,
        task_retries=0,
        redo_all=False,
    )
    assert benchmark.validate_experiment_config(config) == []
    path = fixture["root"] / "manifest.json"
    raw = json.loads(path.read_text())
    if change == "train_examples":
        raw["tasks"][0]["public"]["train_examples"][0]["mean_diff"] += 1
    elif change == "labels":
        binding = raw["tasks"][0]["evaluator"]["labels"]
        path = fixture["root"] / binding["path"]
        labels = json.loads(path.read_bytes())
        labels["rows"][0]["hit"] = not labels["rows"][0]["hit"]
        for key in ("path", "reference_path"):
            label_path = fixture["root"] / binding[key]
            label_path.chmod(0o600)
            label_path.write_text(json.dumps(labels))
        path = fixture["root"] / "manifest.json"
    else:
        old = raw["tasks"][0]["evaluator"]["labels"]
        new_reference = old["reference_path"] + ".new"
        Path(new_reference).write_bytes(Path(old["path"]).read_bytes())
        raw["tasks"][0]["evaluator"]["labels"] = {
            **old,
            "reference_path": new_reference,
        }
    if change == "evaluator_inplace":
        for key in ("path", "reference_path"):
            manifest_path = Path(fixture["manifest"][key])
            manifest_path.chmod(0o600)
            manifest_path.write_text(json.dumps(raw))
        revised = dict(fixture["manifest"])
    else:
        revised = write_json(path, raw)
    revised["sha256"] = fixture["manifest"]["sha256"]
    config.benchmark_config = {"manifest": revised}
    assert any(
        "cached Bio task or evaluator inputs changed" in e
        for e in benchmark.validate_experiment_config(config)
    )


def test_loaded_task_refuses_replaced_manifest_before_public_projection(tmp_path):
    fixture = create_fixture(tmp_path / "fixture")
    benchmark = PerturbHDBenchmark()
    task = benchmark.load_tasks({"manifest": fixture["manifest"]})[0]
    raw = json.loads((fixture["root"] / "manifest.json").read_bytes())
    raw["tasks"][0]["mcp_tool_grants"] = ["artifact_get"]
    for key in ("path", "reference_path"):
        from pathlib import Path

        path = Path(fixture["manifest"][key])
        path.chmod(0o600)
        path.write_text(json.dumps(raw))
    with pytest.raises(ValueError, match="changed JSON evidence"):
        benchmark.public_task(task)
