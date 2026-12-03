"""Synthetic trusted-verifier transport checks, not benchmark quality claims."""

import ast
import hashlib
import json
import sys
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor
import threading
import time

import numpy as np
import pandas as pd
from pathlib import Path
from types import SimpleNamespace

import pytest

from alphadiana.benchmarks.skydiscover._codec import Codec, WireError, dispatch
from alphadiana.benchmarks._source_output import select_complete_source
from alphadiana.benchmarks.skydiscover.scorer import (
    EvoXNativeScorer,
    _correctness,
    _evaluate_original,
    _verdict_excerpt,
)
from alphadiana.benchmarks.skydiscover.scorer import EvoXEvaluationError


class Session:
    def __init__(self):
        self.requests = []

    def call(self, request, **kwargs):
        self.requests.append(request)
        return SimpleNamespace(value=Codec().encode(7), candidate_error=None)


def test_scorer_uses_runtime_owned_private_registry_and_teardown(tmp_path, monkeypatch):
    from alphadiana.harness import native_program

    monkeypatch.chdir(tmp_path)
    captured = {}

    def runner(config):
        captured.update(config=config)
        return SimpleNamespace(
            preflight=lambda: {"runtime": "fixture-independent-of-registry-path"},
            close=lambda: captured.update(closed=True),
        )

    monkeypatch.setattr(native_program, "NativePythonRunner", runner)
    scorer = EvoXNativeScorer()
    public_runtime = {"runtime": "fixture-independent-of-registry-path"}
    scorer.setup(
        {"native": {"python": sys.executable}, "runtime_identity": public_runtime}
    )
    assert not hasattr(captured["config"], "control_root")
    assert scorer.runtime_identity == public_runtime
    assert str(tmp_path) not in json.dumps(scorer.runtime_identity)
    scorer.teardown()
    scorer.teardown()
    assert captured["closed"] is True and scorer.runner is None


def test_select_complete_source_prefers_final_valid_python_block():
    text = (
        "Exploration:\n"
        "```python\nprint('fragment')\n```\n"
        "More exploration:\n"
        "```python\ndef run_packing():\n    return 1\n```\n"
    )
    assert select_complete_source(text, "python") == (
        "def run_packing():\n    return 1"
    )


def test_select_complete_source_skips_invalid_trailing_fence():
    text = (
        "```python\ndef run_packing():\n    return 1\n```\n```python\nfor i<j:\n```\n"
    )
    assert select_complete_source(text, "python") == (
        "def run_packing():\n    return 1"
    )


def test_select_complete_source_preserves_unfenced_source():
    text = "def run_packing():\n    return 1\n"
    assert select_complete_source(text, "python") == text.strip()


def test_select_complete_source_uses_last_complete_cpp_fence():
    text = "```cpp\nint old_value;\n```\n```cpp\nint main() { return 0; }\n```\n"
    assert select_complete_source(text, "cpp") == "int main() { return 0; }"


def test_scorer_forwards_supervisor_registry_without_changing_identity(
    tmp_path, monkeypatch
):
    from alphadiana.harness import native_program as native_runtime

    captured = {}
    identity = {"runtime": "same-executable-and-worker"}

    def runner(config, *, control_root):
        captured["control_root"] = control_root
        return SimpleNamespace(preflight=lambda: identity, close=lambda: None)

    monkeypatch.setattr(native_runtime, "NativePythonRunner", runner)
    scorer = EvoXNativeScorer()
    root = tmp_path / "native-processes"
    scorer.setup({"native": {"python": sys.executable}, "control_root": str(root)})
    assert captured["control_root"] == root
    assert scorer.runtime_identity == identity
    assert str(root) not in json.dumps(scorer.runtime_identity)
    scorer.teardown()


@pytest.mark.parametrize("declared", [None, {"synthetic": 1}, {"synthetic": 2}])
def test_setup_preflights_and_freezes_optional_matching_runtime_identity(
    monkeypatch, declared
):
    from alphadiana.harness import native_program as native_runtime

    calls = []
    actual = {"synthetic": 1}
    runner = SimpleNamespace(
        preflight=lambda: calls.append("preflight") or actual,
        close=lambda: calls.append("close"),
    )
    monkeypatch.setattr(native_runtime, "NativePythonRunner", lambda config: runner)
    config = {"native": {"python": sys.executable}}
    if declared is not None:
        config["runtime_identity"] = declared
    scorer = EvoXNativeScorer()
    if declared == {"synthetic": 2}:
        with pytest.raises(ValueError, match="differs"):
            scorer.setup(config)
        assert calls == ["preflight", "close"]
    else:
        scorer.setup(config)
        assert calls == ["preflight"] and scorer.runtime_identity == actual
        actual["synthetic"] = 7
        assert scorer.runtime_identity == {"synthetic": 1}


@pytest.mark.parametrize(
    "config",
    [
        None,
        {},
        {"native": 7},
        {"native": {}, "unknown": True},
        {"native": {}, "runtime_identity": {}},
        {"native": {}, "runtime_identity": None},
        {"native": {}, "control_root": None},
        {"native": {}, "control_root": ""},
        {"native": {}, "control_root": False},
    ],
)
def test_setup_refuses_invalid_or_conflicting_configuration_before_runtime(
    monkeypatch, config
):
    from alphadiana.harness import native_program as native_runtime

    def unexpected(config):
        raise AssertionError("Invalid scorer configuration started a runtime")

    monkeypatch.setattr(native_runtime, "NativePythonRunner", unexpected)
    with pytest.raises(ValueError):
        EvoXNativeScorer().setup(config)


@pytest.mark.parametrize(
    "source,expected_correct",
    [
        (" \nTOKEN = '```python'\ndef solve():\n    return 7\n\n", True),
        ("```python\ndef solve():\n    return 7\n```\n", False),
    ],
)
def test_scorer_transports_exact_raw_source_and_keeps_invalid_source_attributable(
    tmp_path, monkeypatch, source, expected_correct
):
    # AST parsing models initialization attribution only; no generated Python
    # executes in this test or in the trusted verifier process.
    from alphadiana.benchmarks.skydiscover import scorer as module

    evaluator = tmp_path / "evaluator.py"
    evaluator.write_text(
        "import importlib.util\n"
        "def evaluate(program_path):\n"
        "    try:\n"
        "        spec=importlib.util.spec_from_file_location('program',program_path)\n"
        "        program=importlib.util.module_from_spec(spec)\n"
        "        spec.loader.exec_module(program)\n"
        "        return {'combined_score': program.solve() / 7, 'validity': 1}\n"
        "    except Exception as exc:\n"
        "        return {'combined_score': 0, 'validity': 0, 'error': str(exc)}\n"
    )
    bound = {
        "id": "synthetic_transport_fixture",
        "authority": "search",
        "evaluator_file": str(evaluator),
        "evaluator_env": {},
        "helper_files": {},
        "evaluator_sha256": "a" * 64,
        "evaluator_tree_sha256": "b" * 64,
        "source_revision": "c" * 40,
        "dependency_requirements": [],
    }
    monkeypatch.setattr(module, "validate_native_task", lambda spec, authority: bound)
    received = []

    class SyntheticSession(Session):
        def __init__(self, text):
            super().__init__()
            self.initialization_error = None
            try:
                ast.parse(text)
            except SyntaxError:
                self.initialization_error = json.dumps(
                    {"exception_type": "SyntaxError"}
                )

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

    def start(text, **kwargs):
        received.append(text)
        return SyntheticSession(text)

    scorer = EvoXNativeScorer()
    scorer.runtime_identity = {"synthetic": True}
    scorer.runner = SimpleNamespace(
        preflight=lambda: scorer.runtime_identity, start=start
    )
    result = scorer.score(
        SimpleNamespace(
            metadata={"native_task": {"authority": "search"}}, ground_truth="protected"
        ),
        SimpleNamespace(answer=source, metadata={}),
    )
    assert received == [source]
    assert (
        result.metadata["source_sha256"] == hashlib.sha256(source.encode()).hexdigest()
    )
    assert result.correct is expected_correct
    assert result.score == (1.0 if expected_correct else 0.0)
    if not expected_correct:
        assert (
            result.metadata["candidate_error"]
            == "SyntaxError: candidate execution failed"
        )
        assert result.metadata["candidate_calls"] == 0


@pytest.mark.parametrize("source", [None, 7, "", " \n"])
def test_missing_or_nontext_source_remains_fatal(source):
    scorer = EvoXNativeScorer()
    with pytest.raises(EvoXEvaluationError) as error:
        scorer.score(SimpleNamespace(), SimpleNamespace(answer=source, metadata={}))
    assert error.value.stage == "source"


@pytest.mark.parametrize(
    "import_statement",
    [
        "spec = importlib.util.spec_from_file_location('program', program_path)\n"
        "    program = importlib.util.module_from_spec(spec)\n"
        "    spec.loader.exec_module(program)",
        "program = __import__(os.path.basename(program_path)[:-3])",
    ],
)
def test_only_exact_candidate_import_is_proxied(tmp_path, import_statement):
    evaluator = tmp_path / "evaluator.py"
    evaluator.write_text(
        "import importlib.util, os\n"
        "def evaluate(program_path):\n    " + import_statement + "\n"
        "    result = program.solve()\n"
        "    assert result == 7\n"
        "    return {'combined_score': result / 7}\n"
    )
    session = Session()
    metrics, _, proxy = _evaluate_original(
        {"evaluator_file": str(evaluator), "evaluator_env": {}}, session
    )
    assert metrics["combined_score"] == 1
    assert proxy.calls == 1
    assert session.requests[0]["function"] == "solve"


def test_transport_failure_cannot_be_swallowed_into_measured_zero(tmp_path):
    evaluator = tmp_path / "evaluator.py"
    evaluator.write_text(
        "import importlib.util\n"
        "def evaluate(program_path):\n"
        "    try:\n"
        "        spec=importlib.util.spec_from_file_location('program',program_path)\n"
        "        program=importlib.util.module_from_spec(spec)\n"
        "        spec.loader.exec_module(program)\n"
        "        program.solve()\n"
        "    except Exception:\n"
        "        return {'combined_score': 0}\n"
    )

    class BrokenSession:
        def call(self, request, **kwargs):
            raise OSError("RPC failed")

    with pytest.raises(RuntimeError, match="RPC transport failed"):
        _evaluate_original(
            {"evaluator_file": str(evaluator), "evaluator_env": {}}, BrokenSession()
        )


def test_non_wireerror_decode_failure_cannot_be_swallowed_into_score_zero(tmp_path):
    evaluator = tmp_path / "evaluator.py"
    evaluator.write_text(
        "import importlib.util\n"
        "def evaluate(program_path):\n"
        "    try:\n"
        "        spec=importlib.util.spec_from_file_location('program',program_path)\n"
        "        program=importlib.util.module_from_spec(spec)\n"
        "        spec.loader.exec_module(program)\n"
        "        program.solve()\n"
        "    except Exception:\n"
        "        return {'combined_score': 0}\n"
    )

    class MalformedSession:
        def call(self, request, **kwargs):
            return SimpleNamespace(
                value={"kind": "ndarray", "dtype": [], "data": []}, candidate_error=None
            )

    with pytest.raises(RuntimeError, match="RPC transport failed"):
        _evaluate_original(
            {"evaluator_file": str(evaluator), "evaluator_env": {}}, MalformedSession()
        )


def test_unsupported_trusted_input_is_machinery_not_candidate_zero(tmp_path):
    evaluator = tmp_path / "evaluator.py"
    evaluator.write_text(
        "import importlib.util\n"
        "def evaluate(program_path):\n"
        "    try:\n"
        "        spec=importlib.util.spec_from_file_location('program',program_path)\n"
        "        program=importlib.util.module_from_spec(spec)\n"
        "        spec.loader.exec_module(program)\n"
        "        program.solve(object())\n"
        "    except Exception:\n"
        "        return {'combined_score': 0}\n"
    )
    with pytest.raises(RuntimeError, match="RPC transport failed"):
        _evaluate_original(
            {"evaluator_file": str(evaluator), "evaluator_env": {}}, Session()
        )


def test_candidate_exception_is_an_attributable_original_verdict(tmp_path):
    evaluator = tmp_path / "evaluator.py"
    evaluator.write_text(
        "import importlib.util\n"
        "def evaluate(program_path):\n"
        "    try:\n"
        "        spec=importlib.util.spec_from_file_location('program',program_path)\n"
        "        program=importlib.util.module_from_spec(spec)\n"
        "        spec.loader.exec_module(program)\n"
        "        program.solve()\n"
        "    except Exception as exc:\n"
        "        return {'combined_score': 0, 'error': str(exc)}\n"
    )

    class InvalidCandidate:
        def call(self, request, **kwargs):
            return SimpleNamespace(
                value=None, candidate_error="ValueError: invalid construction"
            )

    metrics, _, proxy = _evaluate_original(
        {"evaluator_file": str(evaluator), "evaluator_env": {}}, InvalidCandidate()
    )
    assert metrics["combined_score"] == 0
    assert "invalid construction" in metrics["error"]
    assert proxy.errors


@pytest.mark.parametrize("direct_import", [False, True])
def test_candidate_initialization_error_reaches_original_import_guard(
    tmp_path, direct_import
):
    evaluator = tmp_path / "evaluator.py"
    importing = (
        "__import__(os.path.basename(program_path)[:-3])"
        if direct_import
        else "spec = importlib.util.spec_from_file_location('program', program_path)\n"
        "        module = importlib.util.module_from_spec(spec)\n"
        "        spec.loader.exec_module(module)"
    )
    evaluator.write_text(
        "import importlib.util, os\n"
        "def evaluate(program_path):\n"
        "    try:\n        " + importing + "\n"
        "    except Exception as exc:\n"
        "        return {'combined_score': 0, 'error': str(exc)}\n"
        "    raise AssertionError('failed candidate import was accepted')\n"
    )
    session = SimpleNamespace(initialization_error="SyntaxError: candidate syntax")
    metrics, _, proxy = _evaluate_original(
        {"evaluator_file": str(evaluator), "evaluator_env": {}}, session
    )
    assert metrics["combined_score"] == 0
    assert "SyntaxError" in metrics["error"]
    assert proxy.calls == 0
    assert proxy.errors


def test_legacy_pickle_transport_is_not_called(tmp_path):
    evaluator = tmp_path / "evaluator.py"
    evaluator.write_text(
        "def run_with_timeout(program_path,timeout_seconds=20):\n"
        "    raise AssertionError('pickle transport must not execute')\n"
        "def evaluate(program_path):\n"
        "    return {'combined_score': run_with_timeout(program_path)}\n"
    )
    session = Session()
    metrics, _, _ = _evaluate_original(
        {"evaluator_file": str(evaluator), "evaluator_env": {}}, session
    )
    assert metrics["combined_score"] == 7
    assert session.requests[0]["function"] == "run_packing"


def test_official_callable_timeout_helper_is_not_replaced(tmp_path):
    evaluator = tmp_path / "evaluator.py"
    evaluator.write_text(
        "import importlib.util\n"
        "def run_with_timeout(func,args=(),kwargs=None,timeout_seconds=30):\n"
        "    return func(*args,**(kwargs or {}))\n"
        "def evaluate(program_path):\n"
        "    spec=importlib.util.spec_from_file_location('program',program_path)\n"
        "    program=importlib.util.module_from_spec(spec)\n"
        "    spec.loader.exec_module(program)\n"
        "    return {'combined_score': run_with_timeout(program.solve,args=(1,))}\n"
    )
    session = Session()
    metrics, _, _ = _evaluate_original(
        {"evaluator_file": str(evaluator), "evaluator_env": {}}, session
    )
    assert metrics["combined_score"] == 7
    assert session.requests[0]["function"] == "solve"
    assert Codec().decode(session.requests[0]["args"]) == (1,)


def test_arc_final_loader_uses_only_original_support_and_proxy(tmp_path):
    support = tmp_path / "arc_support.py"
    support.write_text("def check(value):\n    return value == 7\n")
    evaluator = tmp_path / "post_discovery_eval.py"
    evaluator.write_text(
        "from evaluator import check\n"
        "def load_program_module():\n    raise AssertionError('must proxy')\n"
        "def evaluate():\n"
        "    return {'metrics': {'combined_score': float(check(load_program_module().solve()))}}\n"
    )
    task = {
        "evaluator_file": str(evaluator),
        "evaluator_env": {},
        "arc_support_evaluator_file": str(support),
        "arc_support_evaluator_sha256": hashlib.sha256(
            support.read_bytes()
        ).hexdigest(),
    }
    metrics, _, _ = _evaluate_original(task, Session())
    assert metrics["combined_score"] == 1
    assert Path.cwd() != tmp_path


def test_feedback_excerpt_excludes_private_sandbox_paths():
    assert (
        _verdict_excerpt(
            "Candidate failed: Traceback (most recent call last):\n"
            '  File "/private/task/worker.py", line 1\n'
            "ModuleNotFoundError: No module named 'missing'"
        )
        == "ModuleNotFoundError: candidate execution failed"
    )
    assert (
        _verdict_excerpt("File not found: /private/task/secret.json")
        == "File not found: <path>"
    )
    assert (
        _verdict_excerpt(
            json.dumps(
                {
                    "exception_type": "KeyError",
                    "message_head": "must not expose data",
                    "frames": [{"filename": "/private/task/file.py", "line": 1}],
                }
            )
        )
        == "KeyError: candidate execution failed"
    )


@pytest.mark.parametrize("authority", ["search", "promotion", "final_held_out"])
def test_arc_correct_requires_all_cases_not_just_successful_execution(authority):
    task = {"id": "arc_agi_2", "authority": authority}
    assert not _correctness(
        task, {"combined_score": 0.0, "runs_successfully": 1.0}, False
    )[0]
    metrics = {"combined_score": 1.0, "train_pass_at_2_score": 1.0}
    assert _correctness(task, metrics, False)[0]
    assert not _correctness(task, metrics, True)[0]


def cross_boundary(value):
    return Codec().decode(
        json.loads(json.dumps(Codec().encode(value), allow_nan=False))
    )


def test_arrays_tuples_and_nonfinite_values_remain_data():
    array = np.array([[1.5, np.nan], [np.inf, -np.inf]], dtype=np.float64)
    result = cross_boundary((array, {2: [3]}))
    np.testing.assert_equal(result[0], array)
    assert result[0].dtype == np.float64
    assert result[1] == {2: [3]}


def test_dataframe_preserves_strings_nan_index_and_numeric_dtype():
    frame = pd.DataFrame({"text": ["a", None], "number": [2.5, np.nan]}, index=[8, 9])
    pd.testing.assert_frame_equal(cross_boundary(frame), frame)


def test_cpu_tensors_preserve_shapes_and_dtype():
    torch = pytest.importorskip("torch")
    tensor = torch.tensor([[1, 2], [3, 4]], dtype=torch.int64)
    result = cross_boundary(tensor)
    assert result.dtype == tensor.dtype
    assert torch.equal(result, tensor)


def test_networkx_graph_preserves_directed_edges_and_numeric_attributes():
    nx = pytest.importorskip("networkx")
    graph = nx.DiGraph()
    graph.add_edge("a", "b", cost=0.25, throughput=3)
    result = cross_boundary(graph)
    assert result.is_directed()
    assert list(result.edges(data=True)) == list(graph.edges(data=True))


def test_prism_returns_the_exact_trusted_input_model_objects():
    @dataclass
    class Model:
        model_name: str
        model_size: int
        req_rate: int
        slo: int
        cur_gpu_id: int

    models = [Model("a", 12, 3, 2, 0), Model("b", 13, 4, 3, 1)]
    host = Codec()
    request = {
        "function": "compute_model_placement",
        "args": host.encode((2, models)),
        "kwargs": host.encode({}),
    }
    candidate = SimpleNamespace(compute_model_placement=lambda count, rows: {0: rows})
    result = host.decode(dispatch(candidate, request))
    assert result[0][0] is models[0]
    assert result[0][1] is models[1]


def test_prism_model_mutations_cannot_change_trusted_verifier_inputs():
    @dataclass
    class Model:
        model_name: str
        model_size: int
        req_rate: int
        slo: int
        cur_gpu_id: int

    model = Model("a", 12, 3, 2, 0)
    host = Codec()

    def placement(count, models):
        models[0].model_size = 0
        models[0].req_rate = 0
        return {0: models}

    wire = dispatch(
        SimpleNamespace(compute_model_placement=placement),
        {
            "function": "compute_model_placement",
            "args": host.encode((1, [model])),
            "kwargs": host.encode({}),
        },
    )
    result = host.decode(wire)
    assert result[0][0] is model
    assert model.model_size == 12
    assert model.req_rate == 3


def test_returned_mutated_array_is_honored_without_mutating_original_input():
    original = np.array([1, 2, 3])
    host = Codec()

    def solve(array):
        array[:] = 7
        return array

    wire = dispatch(
        SimpleNamespace(solve=solve),
        {
            "function": "solve",
            "args": host.encode((original,)),
            "kwargs": host.encode({}),
        },
    )
    np.testing.assert_array_equal(host.decode(wire), [7, 7, 7])
    np.testing.assert_array_equal(original, [1, 2, 3])


def test_cloudcast_returns_only_the_four_verifier_fields():
    topology = SimpleNamespace(
        src="a",
        dsts=["b"],
        num_partitions=1,
        paths={"b": {"0": [["a", "b", {"cost": 1.0}]]}},
    )
    result = cross_boundary(topology)
    result.set_num_partitions(2)
    assert result.num_partitions == 2
    assert result.paths == topology.paths


def test_evolved_reorder_constructs_a_new_instance_for_each_official_call():
    created = []

    class Evolved:
        def __init__(self):
            created.append(self)

        def reorder(self, frame, *, row_stop):
            assert row_stop == 4
            return frame, None

    frame = pd.DataFrame({"a": ["x"]})
    for _ in range(2):
        host = Codec()
        result = dispatch(
            SimpleNamespace(Evolved=Evolved),
            {
                "function": "Evolved.reorder",
                "args": host.encode((frame,)),
                "kwargs": host.encode({"row_stop": 4}),
            },
        )
        pd.testing.assert_frame_equal(host.decode(result)[0], frame)
    assert len(created) == 2


@pytest.mark.parametrize(
    "value",
    [
        {"kind": "pickle", "data": "not-executable"},
        {"kind": "model_ref", "id": "nonexistent"},
        {"kind": "ndarray", "dtype": "object", "data": []},
        {"kind": "mapping", "items": [["a", 1], ["a", 2]]},
    ],
)
def test_unknown_constructors_and_references_are_rejected(value):
    with pytest.raises(WireError):
        Codec().decode(value)


def test_concurrent_verifiers_serialize_process_global_import_and_cwd_state(tmp_path):
    original_cwd, original_path = Path.cwd(), list(sys.path)
    activity = {"active": 0, "peak": 0}
    activity_lock = threading.Lock()
    started = threading.Barrier(2)

    class SlowSession(Session):
        def call(self, request, **kwargs):
            with activity_lock:
                activity["active"] += 1
                activity["peak"] = max(activity["peak"], activity["active"])
            try:
                time.sleep(0.03)
                return super().call(request, **kwargs)
            finally:
                with activity_lock:
                    activity["active"] -= 1

    def evaluate(index):
        directory = tmp_path / str(index)
        directory.mkdir()
        (directory / "utils.py").write_text(f"MARKER = {index}\n")
        evaluator = directory / "evaluator.py"
        evaluator.write_text(
            "import importlib.util\nfrom utils import MARKER\n"
            "def evaluate(program_path):\n"
            "    spec=importlib.util.spec_from_file_location('program',program_path)\n"
            "    program=importlib.util.module_from_spec(spec)\n"
            "    spec.loader.exec_module(program)\n"
            "    assert program.solve() == 7\n"
            "    return {'combined_score': MARKER}\n"
        )
        started.wait(timeout=5)
        metrics, _, _ = _evaluate_original(
            {"evaluator_file": str(evaluator), "evaluator_env": {}}, SlowSession()
        )
        return metrics["combined_score"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(evaluate, (1, 2))) == [1, 2]
    assert activity["peak"] == 1
    assert Path.cwd() == original_cwd and sys.path == original_path


@pytest.mark.parametrize(
    "metrics,raises",
    [
        ({"combined_score": 0, "validity": 0}, False),
        ({"combined_score": 0, "validity": 0, "error": "invalid candidate"}, False),
        ({"combined_score": float("nan")}, True),
        ({"combined_score": 0, "error": 1}, True),
        ({"combined_score": 0, "error": 0}, True),
        ({}, True),
    ],
)
def test_measured_zero_is_not_confused_with_missing_or_invalid_measurement(
    monkeypatch, metrics, raises
):
    from contextlib import nullcontext
    from alphadiana.benchmarks.skydiscover import scorer as module

    bound = {
        "id": "synthetic",
        "authority": "search",
        "helper_files": {},
        "evaluator_sha256": "a" * 64,
        "evaluator_tree_sha256": "b" * 64,
        "source_revision": "c" * 40,
        "dependency_requirements": [],
    }
    monkeypatch.setattr(module, "validate_native_task", lambda *args: bound)
    monkeypatch.setattr(
        module,
        "_evaluate_original",
        lambda *args: (metrics, {}, SimpleNamespace(errors=[], calls=1)),
    )
    scorer = EvoXNativeScorer()
    scorer.runtime_identity = {"synthetic_runtime": True}
    scorer.runner = SimpleNamespace(
        preflight=lambda: scorer.runtime_identity,
        start=lambda *args, **kwargs: nullcontext(Session()),
    )
    response = SimpleNamespace(answer="def solve(): return 0\n", metadata={})
    task = SimpleNamespace(
        metadata={"native_task": {"authority": "search"}}, ground_truth="private"
    )
    if raises:
        with pytest.raises(EvoXEvaluationError) as error:
            scorer.score(task, response)
        assert error.value.error_type == "verifier_error"
        assert response.metadata["evox_evaluation"]["valid_evaluation"] is False
    else:
        result = scorer.score(task, response)
        assert result.score == 0 and result.correct is False
        assert "error" not in result.metadata
        assert result.metadata["source_revision"] == "c" * 40


@pytest.mark.parametrize("version", [None, "1.0", "2.3"])
def test_task_preflight_and_direct_score_check_candidate_runtime_dependencies(
    monkeypatch, version
):
    import importlib.metadata
    from contextlib import nullcontext
    from alphadiana.benchmarks.skydiscover import scorer as module

    calls = []
    identity = {"software_roots": ["/foreign/runtime/site-packages"]}
    bound = {
        "id": "synthetic",
        "authority": "search",
        "helper_files": {},
        "evaluator_sha256": "a" * 64,
        "evaluator_tree_sha256": "b" * 64,
        "source_revision": "c" * 40,
        "dependency_requirements": ["candidate_package>=2"],
    }

    def distributions(*, path):
        assert path == identity["software_roots"]
        calls.append("distributions")
        return (
            []
            if version is None
            else [
                SimpleNamespace(metadata={"Name": "candidate_package"}, version=version)
            ]
        )

    def preflight():
        calls.append("runtime")
        return identity

    def start(*args, **kwargs):
        calls.append("candidate")
        return nullcontext(Session())

    monkeypatch.setattr(importlib.metadata, "distributions", distributions)
    monkeypatch.setattr(module, "validate_native_task", lambda *args: bound)
    monkeypatch.setattr(
        module,
        "_evaluate_original",
        lambda *args: (
            {"combined_score": 0, "validity": 0},
            {},
            SimpleNamespace(errors=[], calls=1),
        ),
    )
    scorer = EvoXNativeScorer()
    scorer.runtime_identity = identity
    scorer.runner = SimpleNamespace(preflight=preflight, start=start)
    task = SimpleNamespace(
        metadata={"native_task": {"authority": "search"}}, ground_truth="private"
    )
    response = SimpleNamespace(answer="def solve(): return 0\n", metadata={})
    if version == "2.3":
        scorer.validate_task(task)
        result = scorer.score(task, response)
        assert result.metadata["dependency_versions"] == {"candidate_package": "2.3"}
        assert calls == ["distributions", "distributions", "candidate"]
    else:
        with pytest.raises(ValueError):
            scorer.validate_task(task)
        with pytest.raises(EvoXEvaluationError) as error:
            scorer.score(task, response)
        assert isinstance(error.value.__cause__, ValueError)
        assert calls == ["distributions", "distributions"]
        assert response.metadata["evox_evaluation"]["valid_evaluation"] is False
