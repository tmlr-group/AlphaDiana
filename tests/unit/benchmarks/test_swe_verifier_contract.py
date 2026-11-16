"""Prebuilt SWE images and exact patch bytes are verifier inputs, not build requests."""

import json
from types import SimpleNamespace

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.benchmarks.swe_bench import scorer as module
from alphadiana.harness.base import AgentResponse
from alphadiana.results.statistics import RunStatistics
from alphadiana.results.store import ResultStore


_PATCH_FAILED = ">>>>> Patch Apply Failed"
_RESET_FAILED = ">>>>> Reset Failed"
_TESTS_ERROR = ">>>>> Tests Errored"
_TESTS_TIMEOUT = ">>>>> Tests Timed Out"
_TIMEOUT_FOOTER = "Timeout error: 1800 seconds exceeded."


@pytest.mark.parametrize("ending", ["\n", " \n", ""])
def test_remote_image_skips_builds_and_preserves_patch_context(swe_evaluation, ending):
    scorer, task, tmp_path = swe_evaluation
    patch = "diff --git a/f b/f\n--- a/f\n+++ b/f\n@@ -1 +1 @@\n-old\n+new" + ending
    expected = patch if patch.endswith("\n") else patch + "\n"
    report = {"fixture": {"resolved": True, "patch_successfully_applied": True}}
    (tmp_path / "report.json").write_text(json.dumps(report))

    def run_instance(spec, prediction, *args, **kwargs):
        assert prediction["model_patch"] == expected
        return {"completed": True}

    scorer._runtime_api()["run_instance"] = run_instance
    assert scorer.score(task, AgentResponse(patch)).correct


@pytest.fixture
def swe_evaluation(tmp_path, monkeypatch):
    task = BenchmarkTask(
        "swe_fixture",
        "Fix",
        "reference",
        {
            "instance_id": "fixture",
            "repo": "owner/repo",
            "base_commit": "commit",
        },
    )
    runtime = {
        "docker": object(),
        "make_test_spec": lambda *args, **kwargs: SimpleNamespace(is_remote_image=True),
        "run_instance": lambda *args, **kwargs: {
            "completed": (tmp_path / "report.json").exists()
        },
        "KEY_INSTANCE_ID": "instance_id",
        "KEY_MODEL": "model_name_or_path",
        "KEY_PREDICTION": "model_patch",
        "LOG_REPORT": "report.json",
        "LOG_INSTANCE": "run_instance.log",
        "LOG_TEST_OUTPUT": "test_output.txt",
        "APPLY_PATCH_FAIL": _PATCH_FAILED,
        "RESET_FAILED": _RESET_FAILED,
        "TESTS_ERROR": _TESTS_ERROR,
        "TESTS_TIMEOUT": _TESTS_TIMEOUT,
    }
    scorer = module.SWEBenchScorer()
    monkeypatch.setattr(scorer, "_runtime_api", lambda: runtime)
    monkeypatch.setattr(scorer, "_set_eval_log_dir", lambda runtime: None)
    monkeypatch.setattr(scorer, "_docker_client", lambda docker: object())
    monkeypatch.setattr(scorer, "_log_dir_for", lambda *args: tmp_path)
    monkeypatch.setattr(
        module, "harden_test_spec_repo_clone", lambda *args, **kwargs: None
    )
    return scorer, task, tmp_path


@pytest.mark.parametrize(
    "patch,patch_applied,instance_log,test_output,score,marker",
    [
        ("", None, "", "", 0.0, None),
        (
            "diff",
            None,
            f"2026-11-13 - INFO - {_PATCH_FAILED}:\ninvalid patch",
            "",
            0.0,
            _PATCH_FAILED,
        ),
        ("diff", None, _TESTS_TIMEOUT, "", None, _TESTS_TIMEOUT),
        (
            "diff",
            None,
            "",
            f"partial output\n\n{_TIMEOUT_FOOTER}",
            None,
            _TIMEOUT_FOOTER,
        ),
        ("diff", False, "", _RESET_FAILED, None, _RESET_FAILED),
        ("diff", False, "", _TESTS_ERROR, None, _TESTS_ERROR),
        ("diff", False, "", _PATCH_FAILED, None, "invalid_test_report"),
        ("diff", True, "", "", 0.0, None),
    ],
)
def test_swe_verifier_failures_remain_unmeasured(
    swe_evaluation, patch, patch_applied, instance_log, test_output, score, marker
):
    scorer, task, tmp_path = swe_evaluation
    if patch_applied is not None:
        report = {
            "fixture": {"resolved": False, "patch_successfully_applied": patch_applied}
        }
        (tmp_path / "report.json").write_text(json.dumps(report))
    (tmp_path / "run_instance.log").write_text(instance_log)
    (tmp_path / "test_output.txt").write_text(test_output)

    response = AgentResponse(patch)
    result = scorer.score(task, response)
    assert result.score == score
    assert result.correct is (None if score is None else False)
    store = ResultStore(
        str(tmp_path), "results", run_metadata={"scorer_name": "swe_bench"}
    )
    store.append(task, response, result)
    records = store.load()
    assert records[0]["score_status"] == (
        "scorer_error" if score is None else "valid_scored"
    )
    assert records[0]["score_metadata"].get("status_marker") == marker
    stats = RunStatistics.from_records(records)
    assert len(stats.valid) == int(score is not None)


@pytest.mark.parametrize("cached,force", [(True, False), (False, False), (True, True)])
def test_remote_sandbox_uses_image_cache_or_pull(tmp_path, monkeypatch, cached, force):
    from unittest.mock import Mock

    from alphadiana.harness.environments.swebench_container import SWEBenchContainerSandbox

    class MissingImage(Exception):
        pass

    client = Mock()
    if not cached:
        client.images.get.side_effect = MissingImage
    runtime = {
        "docker": SimpleNamespace(errors=SimpleNamespace(ImageNotFound=MissingImage)),
        "setup_logger": Mock(),
        "close_logger": Mock(),
    }
    sandbox = SWEBenchContainerSandbox()
    sandbox._config = {"force_rebuild": force}
    sandbox._log_dir = tmp_path
    monkeypatch.setattr(sandbox, "_runtime_api", lambda: runtime)
    monkeypatch.setattr(sandbox, "_docker_client", lambda docker: client)
    task = BenchmarkTask("swe_fixture", "Fix", None, {"instance_id": "fixture"})
    spec = SimpleNamespace(is_remote_image=True, instance_image_key="owned:fixture")
    sandbox._build_image(task, spec)
    assert client.images.pull.call_count == int(force or not cached)
    runtime["close_logger"].assert_called_once()


@pytest.mark.parametrize("owner", ["sandbox", "scorer"])
@pytest.mark.parametrize("engine", ["docker", "podman"])
@pytest.mark.parametrize("configured", [None, 240])
def test_container_start_can_exceed_sdk_default_timeout(tmp_path, owner, engine, configured):
    from alphadiana.harness.environments.swebench_container import SWEBenchContainerSandbox

    settings = {"container_engine": engine, "docker_api_version": "1.40", "log_dir": str(tmp_path)}
    if configured is not None:
        settings["docker_api_timeout"] = configured
    provider = SWEBenchContainerSandbox() if owner == "sandbox" else module.SWEBenchScorer()
    provider.setup(settings)
    observed = {}

    def from_env(**kwargs):
        observed.update(kwargs)
        deadline = kwargs.get("timeout", 60)

        def start():
            # Real A100 startup took 60.6s; the SDK's default 60s fails first.
            if deadline <= 61:
                raise TimeoutError("Container startup exceeded Docker SDK deadline")
            return "running"

        return SimpleNamespace(containers=SimpleNamespace(run=start))

    client = provider._docker_client(SimpleNamespace(from_env=from_env))
    assert client.containers.run() == "running"
    assert observed["timeout"] == (configured if configured is not None else 180)
    assert observed.get("version") == ("1.40" if engine == "podman" else None)


@pytest.mark.parametrize("owner", ["sandbox", "scorer"])
@pytest.mark.parametrize("configured", [None, "", " \t ", " 1.40 "])
@pytest.mark.parametrize("environment", [" 1.44 ", " "])
def test_podman_version_policy_matches_runtime_and_provenance(
    tmp_path, monkeypatch, owner, configured, environment
):
    from alphadiana.harness.environments.swebench_container import SWEBenchContainerSandbox
    from alphadiana.workflows.runner import _sandbox_config_provenance_metadata

    monkeypatch.setenv("ALPHADIANA_PODMAN_DOCKER_API_VERSION", environment)
    settings = {
        "container_engine": "podman",
        "docker_api_version": configured,
        "log_dir": str(tmp_path),
    }
    provider = SWEBenchContainerSandbox() if owner == "sandbox" else module.SWEBenchScorer()
    provider.setup(settings)
    expected = str(configured or "").strip() or environment.strip() or "1.41"
    observed = {}

    def from_env(**kwargs):
        observed.update(kwargs)
        return object()

    provider._docker_client(SimpleNamespace(from_env=from_env))
    provenance = _sandbox_config_provenance_metadata(
        SimpleNamespace(sandbox_name="swebench_container", sandbox_config=settings)
    )
    assert observed["version"] == expected
    assert provider._docker_api_version == provenance["docker_api_version"] == expected
