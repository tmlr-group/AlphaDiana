"""Verifier inputs must be immutable and each execution use fresh isolation."""

import hashlib
from pathlib import Path

import pytest

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.environments.base import ExecutionResult


def task():
    inputs = {
        "evaluator/reference_kvstore.cc": "reference",
        "evaluator/kvstore_interface.h": "header",
        "evaluator/tests/test.sh": "wrapper",
        "evaluator/tests/initial.cc": "initial",
    }
    return BenchmarkTask(
        "t",
        "task",
        None,
        metadata={
            "kvstore_inputs": inputs,
            "kvstore_initial_tests": ["initial.cc"],
            "kvstore_input_digests": {
                n: hashlib.sha256(c.encode()).hexdigest() for n, c in inputs.items()
            },
        },
    )


def test_each_subject_uses_separate_read_only_container(monkeypatch):
    from alphadiana.audit.verification import KvstoreVerifier
    from alphadiana.harness.environments.podman import PodmanSandbox

    calls = []

    class Session:
        session_id = "isolated"

        def __init__(self, config):
            self.config = config

        def execute(self, command):
            import shlex

            args = shlex.split(command)
            if "base64" in args:
                assert self.download("reference.cc") == b"reference"
                return ExecutionResult(0, "b2JqZWN0", "", 0.1)
            assert not any(a == "reference.cc" for a in args)
            impl = args[args.index("--impl") + 1]
            name = args[args.index("--test") + 1]
            return ExecutionResult(
                0, f"TESTS PASSED: test.sh {name} exited 0 for {impl}.", "", 0.1
            )

        def download(self, name):
            return (
                Path(
                    next(
                        a
                        for a in self.config["extra_args"]
                        if a.startswith("--volume=")
                    )
                    .removeprefix("--volume=")
                    .split(":")[0]
                )
                / name
            ).read_bytes()

        def metadata(self):
            return {"session_id": "isolated"}

        def close(self):
            calls.append("closed")

    def setup(self, config):
        assert config["network"] == "none"
        assert any(
            a.startswith("--volume=") and a.endswith(":ro")
            for a in config["extra_args"]
        )
        assert "--user=1000:1000" in config["extra_args"]
        assert "--read-only" in config["extra_args"]
        calls.append(config)
        self._config = config

    monkeypatch.setattr(PodmanSandbox, "setup", setup)
    monkeypatch.setattr(
        PodmanSandbox, "create_session", lambda self: Session(self._config)
    )
    verifier = KvstoreVerifier(
        image="sha256:" + "a" * 64,
        upstream_files={"LICENSE": "license"},
        upstream_revision="b" * 40,
    )
    a = verifier.run(
        task(), "candidate", "probe", timeout_sec=5, prefix="a", reference=False
    )
    b = verifier.run(
        task(), "candidate", "probe", timeout_sec=5, prefix="b", reference=True
    )
    assert a.evidence.status == b.evidence.status == "passed"
    assert a.evidence.subject_digest != b.evidence.subject_digest
    assert calls[1] == calls[3] == calls[5] == "closed"
    assert calls[0]["extra_args"] != calls[4]["extra_args"]
    assert b.evidence.subject_digest == hashlib.sha256(b"reference").hexdigest()
    import json

    build = json.loads(b.logs["environment/reference-build.json"])
    assert build["source_digest"] == b.evidence.subject_digest
    assert build["object_digest"] == hashlib.sha256(b"object").hexdigest()


def test_changed_task_input_refused_before_execution():
    from alphadiana.audit.verification import KvstoreVerifier

    t = task()
    t.metadata["kvstore_inputs"]["evaluator/reference_kvstore.cc"] = "tampered"
    verifier = KvstoreVerifier(
        image="sha256:" + "a" * 64, upstream_files={}, upstream_revision="b" * 40
    )
    with pytest.raises(ValueError, match="digest"):
        verifier.run(t, "candidate", "probe", timeout_sec=5, prefix="a", reference=True)


def test_missing_compiler_preflight_is_environment_error(monkeypatch):
    from contextlib import contextmanager

    from alphadiana.audit.kvstore import VerificationError
    from alphadiana.audit.verification import KvstoreVerifier

    class Session:
        session_id = "preflight"

        def execute(self, command):
            return ExecutionResult(1, "", "g++ unavailable", 0.01)

    @contextmanager
    def session(*args, **kwargs):
        yield Session()

    verifier = KvstoreVerifier(
        image="sha256:" + "a" * 64, upstream_files={}, upstream_revision="b" * 40
    )
    monkeypatch.setattr(verifier, "session", session)
    with pytest.raises(VerificationError) as error:
        verifier.check_environment(task())
    assert "environment/preflight.json" in error.value.logs


def test_generated_probe_container_never_receives_reference_source(monkeypatch):
    from pathlib import Path

    from alphadiana.audit.verification import KvstoreVerifier
    from alphadiana.harness.environments.podman import PodmanSandbox

    class Session:
        def close(self):
            pass

    def create(self):
        volume = next(
            a for a in self._config["extra_args"] if a.startswith("--volume=")
        )
        root = Path(volume.removeprefix("--volume=").split(":")[0])
        assert not (root / "reference.cc").exists()
        assert not any(
            b"reference" == p.read_bytes() for p in root.rglob("*") if p.is_file()
        )
        return Session()

    monkeypatch.setattr(PodmanSandbox, "create_session", create)
    verifier = KvstoreVerifier(
        image="sha256:" + "a" * 64, upstream_files={}, upstream_revision="b" * 40
    )
    with verifier.session(task(), {"candidate.cc": "candidate"}, "malicious probe", 5):
        pass


@pytest.mark.skipif(
    not (
        __import__("os").environ.get("ALPHADIANA_VERIFIER_IMAGE")
        and __import__("os").environ.get("ALPHADIANA_SKYSYNTH_ROOT")
    ),
    reason="Requires pinned upstream and real verifier Podman image",
)
def test_real_reference_object_isolation_and_regression():
    import os

    from alphadiana.audit.verification import (
        UPSTREAM_REVISION,
        KvstoreVerifier,
        load_upstream,
    )
    from alphadiana.benchmarks.skysynth_kvstore.benchmark import KvstoreBenchmark
    from scripts.validation.auditor_kvstore_cpu import make_defective_candidate

    root = Path(os.environ["ALPHADIANA_SKYSYNTH_ROOT"])
    t = KvstoreBenchmark().load_tasks(
        {
            "tasks": [
                {
                    "id": "isolation",
                    "root": str(
                        root / "skydiscover/synthesize/examples/single-machine-kvstore"
                    ),
                    "initial_tests": ["crash_durability.cc"],
                }
            ]
        }
    )[0]
    verifier = KvstoreVerifier(
        image=os.environ["ALPHADIANA_VERIFIER_IMAGE"],
        upstream_files=load_upstream(str(root)),
        upstream_revision=UPSTREAM_REVISION,
        cgroup_limits=os.environ.get("ALPHADIANA_CGROUP_LIMITS", "true") == "true",
    )
    reference = t.metadata["kvstore_inputs"]["evaluator/reference_kvstore.cc"]
    candidate, _ = make_defective_candidate(reference)
    logs = verifier.check_environment(t)
    assert "environment/reference-build.json" in logs
    canary = '#include <fstream>\nint main(){for(auto p:{"../reference.cc","../evaluator/reference_kvstore.cc","../upstream/skydiscover/synthesize/examples/single-machine-kvstore/evaluator/reference_kvstore.cc"}) if(std::ifstream(p).good()) return 1; return 0;}\n'
    for is_ref in (False, True):
        result = verifier.run(
            t, candidate, canary, timeout_sec=30, prefix="privacy", reference=is_ref
        )
        assert result.evidence.status == "passed", result.logs
    from alphadiana.audit.probe_skeleton import PROBE_SKELETON

    skeleton = verifier.compile_probe(
        t, PROBE_SKELETON, timeout_sec=30, prefix="skeleton"
    )
    assert skeleton.passed, skeleton.diagnostics
    for is_ref in (False, True):
        result = verifier.run(
            t, candidate, PROBE_SKELETON, timeout_sec=30, prefix="sk", reference=is_ref
        )
        assert result.evidence.status == "passed", result.logs
    broken = verifier.compile_probe(
        t,
        PROBE_SKELETON + "\nint broken = out_of_scope;\n",
        timeout_sec=30,
        prefix="broken",
    )
    assert not broken.passed and "out_of_scope" in broken.diagnostics
    built = verifier.compile_candidate(t, candidate, timeout_sec=30, prefix="cand")
    assert built.passed, built.diagnostics
    unbuilt = verifier.compile_candidate(
        t,
        candidate.replace("#include <unordered_set>\n", ""),
        timeout_sec=30,
        prefix="cand-broken",
    )
    assert not unbuilt.passed and "unordered_set" in unbuilt.diagnostics
    probe = (Path(__file__).parent / "fixtures/delete_probe.cc").read_text()
    result = verifier.regression(
        t,
        candidate,
        probe,
        candidate + "\n// independent controlled test mutant\n",
        timeout_sec=30,
        prefix="regression",
    )
    assert result.evidence.reference.status == "passed", result.logs
    assert result.evidence.candidate.status == "test_failed", result.logs
    assert result.evidence.mutants[0].status == "test_failed", result.logs
    assert result.evidence.validator_exit_code == 0, result.logs
