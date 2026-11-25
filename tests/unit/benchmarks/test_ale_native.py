"""Native ALE admission and trusted/untrusted boundary regressions (no model work)."""

from enum import Enum
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace
import json
import sys

import pytest

from alphadiana.benchmarks.ale.ale_bench import ALEBenchBenchmark, ALEBenchScorer
from alphadiana.benchmarks.ale.native import PROFILE
from alphadiana.benchmarks.ale.native import profile, worker



def test_legacy_ale_paths_use_the_same_implementations():
    old = "alphadiana.benchmarks"
    current = old + ".ale"
    assert import_module(old + ".ale_bench") is import_module(current + ".ale_bench")
    bridge = import_module(current + ".ale_native")
    native = import_module(current + ".native")
    assert bridge.PROFILE == native.PROFILE
    assert bridge.NativeALEProfile is native.NativeALEProfile
    for name in ("official", "prepare", "process", "profile", "worker"):
        assert import_module(old + ".ale_native." + name) is import_module(
            current + ".native." + name
        )


@pytest.fixture
def verdicts(monkeypatch):
    class Verdict(str, Enum):
        ACCEPTED = "ACCEPTED"
        WRONG_ANSWER = "WRONG_ANSWER"
        RUNTIME_ERROR = "RUNTIME_ERROR"
        TIME_LIMIT_EXCEEDED = "TIME_LIMIT_EXCEEDED"
        MEMORY_LIMIT_EXCEEDED = "MEMORY_LIMIT_EXCEEDED"
        OUTPUT_LIMIT_EXCEEDED = "OUTPUT_LIMIT_EXCEEDED"

    monkeypatch.setitem(
        sys.modules, "ale_bench.result", SimpleNamespace(JudgeResult=Verdict)
    )
    return Verdict


def test_stdio_submission_keeps_byte_streams_and_zero_exit():
    namespace = {}
    exec(
        worker.submission_wrapper(
            "import sys\nsys.stdout.buffer.write(sys.stdin.buffer.read().upper())\nsys.exit(0)"
        ),
        namespace,
    )
    original = sys.stdin
    assert namespace["solve"]("hello\n") == "HELLO\n"
    assert sys.stdin is original


def test_nonzero_exit_is_candidate_failure():
    namespace = {}
    exec(worker.submission_wrapper("raise SystemExit(3)"), namespace)
    with pytest.raises(RuntimeError, match="nonzero"):
        namespace["solve"]("")


@pytest.mark.parametrize(
    "error,expected",
    [
        ("Candidate exceeded wall-time limit", "TIME_LIMIT_EXCEEDED"),
        ("Candidate exceeded reactive RSS limit", "MEMORY_LIMIT_EXCEEDED"),
        ("Candidate exceeded bounded output limit", "OUTPUT_LIMIT_EXCEEDED"),
        ("ValueError", "RUNTIME_ERROR"),
    ],
)
def test_candidate_verdict_is_explicit(verdicts, error, expected):
    assert worker.candidate_verdict(error).value == expected


@pytest.mark.parametrize(
    "code,stderr,expected",
    [
        (0, "Score = 3302174\n", ("ACCEPTED", 3302174)),
        (1, "wrong answer: invalid route\n", ("WRONG_ANSWER", 0)),
    ],
)
def test_official_tester_owns_score(
    monkeypatch, verdicts, tmp_path, code, stderr, expected
):
    def run(argv, **kwargs):
        assert Path(argv[1]).read_text() == "protected input"
        assert Path(argv[2]).read_text() == "candidate output"
        return SimpleNamespace(returncode=code, stderr=stderr)

    monkeypatch.setattr(worker, "run_owned", run)
    verdict, score = worker.judge_output(
        "tester", "protected input", "candidate output", trusted_root=tmp_path
    )
    assert (verdict.value, score) == expected


@pytest.mark.parametrize(
    "code,stderr", [(1, "panic!"), (0, "Score = NaN"), (0, "Score = 1\nextra")]
)
def test_judge_infrastructure_failure_is_not_zero(
    monkeypatch, verdicts, tmp_path, code, stderr
):
    monkeypatch.setattr(
        worker,
        "run_owned",
        lambda *a, **k: SimpleNamespace(returncode=code, stderr=stderr),
    )
    with pytest.raises(RuntimeError, match="tester failed"):
        worker.judge_output("tester", "input", "output", trusted_root=tmp_path)


@pytest.mark.parametrize(
    "changes",
    [
        {"code_language": "cpp20"},
        {"problem_ids": ["ahc001"]},
        {"judge_version": "202301"},
        {"lite_version": "true"},
        {"unknown": 1},
    ],
)
def test_unsupported_benchmark_config_rejected_before_effects(monkeypatch, changes):
    def forbidden(*args, **kwargs):
        pytest.fail("profile admission must not run")

    monkeypatch.setattr(profile.NativeALEProfile, "__init__", forbidden)
    config = {
        "execution_profile": PROFILE,
        "problem_ids": ["ahc027"],
        "code_language": "python",
        **changes,
    }
    with pytest.raises(ValueError):
        ALEBenchBenchmark().load_tasks(config)


@pytest.mark.parametrize(
    "changes",
    [
        {"num_workers": True},
        {"num_workers": 2},
        {"reuse_containers": "false"},
        {"session_duration_seconds": 0},
        {"session_duration_seconds": float("nan")},
        {"session_duration_seconds": True},
        {"typo": 1},
    ],
)
def test_unsupported_scorer_config_rejected_before_effects(monkeypatch, changes):
    monkeypatch.setattr(
        profile.NativeALEProfile,
        "__init__",
        lambda *a, **k: pytest.fail("unexpected admission"),
    )
    with pytest.raises(ValueError):
        ALEBenchScorer().setup({"execution_profile": PROFILE, **changes})


def test_tools_and_asset_drift_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(profile, "verify_official", lambda: None)
    monkeypatch.setattr(profile.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(profile.platform, "machine", lambda: "arm64")
    archive = tmp_path / "ahc027.zip"
    archive.write_bytes(b"fixture")
    monkeypatch.setattr(profile, "ARCHIVE_SHA256", profile.file_digest(archive))
    binaries = {}
    for name in ("gen", "tester", "vis"):
        path = tmp_path / name
        path.write_bytes(name.encode())
        path.chmod(0o700)
        binaries[name] = profile.file_digest(path)
    receipt = tmp_path / "receipt.json"
    receipt.write_text(
        json.dumps(
            {
                "profile": PROFILE,
                "archive_sha256": profile.file_digest(archive),
                "binaries": binaries,
            }
        )
    )
    config = {
        "python": sys.executable,
        "archive": str(archive),
        "tools_receipt": str(receipt),
        "tools_receipt_sha256": profile.file_digest(receipt),
    }
    admitted = profile.NativeALEProfile(config)
    assert admitted.identity["archive_sha256"] == profile.file_digest(archive)
    (tmp_path / "tester").write_bytes(b"changed")
    with pytest.raises(ValueError, match="tester does not match"):
        profile.NativeALEProfile(config)
    archive.write_bytes(b"changed")
    with pytest.raises(ValueError, match="unchanged official"):
        profile.NativeALEProfile(config)


def test_process_admission_failure_stops_the_waiting_worker(monkeypatch, tmp_path):
    from alphadiana.benchmarks.ale.native import process

    events = []
    child = SimpleNamespace(
        pid=123,
        kill=lambda: events.append("kill"),
        wait=lambda **kw: events.append("wait"),
    )
    monkeypatch.setattr(process.subprocess, "Popen", lambda *a, **kw: child)
    monkeypatch.setattr(process.owned, "control_directory", lambda *a, **kw: tmp_path)

    def denied(pid):
        raise process.psutil.AccessDenied(pid)

    monkeypatch.setattr(process.psutil, "Process", denied)
    with pytest.raises(process.psutil.AccessDenied):
        process.run_owned(["trusted-worker"], control_root=tmp_path, timeout=1)
    assert events == ["kill", "wait"]


@pytest.mark.parametrize("cleanup_fails", [False, True])
def test_invocation_removes_scratch_only_after_ownership_settles(
    monkeypatch, tmp_path, cleanup_fails
):
    root = tmp_path / "owned"
    root.mkdir(mode=0o700)
    instance = profile.NativeALEProfile.__new__(profile.NativeALEProfile)
    instance.config = {}
    instance.archive = tmp_path / "ahc027.zip"
    instance.python = Path(sys.executable)
    instance.library = None
    instance.digest = "identity"
    monkeypatch.setattr(profile.tempfile, "mkdtemp", lambda **kw: str(root))

    def launch(*args, **kwargs):
        assert kwargs["env"]["TMPDIR"] == str(root)
        (root / "private-input").write_text("protected")
        return SimpleNamespace(stdout=json.dumps({"profile_digest": "identity"}))

    monkeypatch.setattr(profile, "run_owned", launch)
    cleaned = []
    monkeypatch.setattr(
        profile, "cleanup_native_processes", lambda path: cleaned.append(path)
    )

    def cleanup(path):
        if cleanup_fails:
            raise RuntimeError("cannot stop owned process")

    monkeypatch.setattr(profile, "cleanup", cleanup)
    if cleanup_fails:
        with pytest.raises(RuntimeError, match="records retained"):
            instance.invoke("metadata", lite_version=True)
        assert (root / "private-input").exists()
    else:
        assert (
            instance.invoke("metadata", lite_version=True)["profile_digest"]
            == "identity"
        )
        assert not root.exists()
    assert cleaned == [root / "control"]
