"""Controlled, model-free CPU smoke for the Auditor verification boundary.

Run from an installed Diana checkout. Requires a pinned SkySynth source checkout
and an existing rootless Podman image containing Python 3, Bash, timeout and g++.
The known defect, probe and restored candidate are constructed fixtures. This
is NOT evidence of model discovery, solver repair, or full issue #129 acceptance.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import uuid
from dataclasses import asdict
from pathlib import Path

from alphacore.execution.container_runtime.podman_cli import PodmanCLI

from alphadiana.audit.evidence import FindingEvidence, assess_finding
from alphadiana.audit.kvstore import (
    VerificationError,
    run_kvstore_test,
    validate_kvstore_regression,
)
from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.harness.base import AgentResponse
from alphadiana.harness.environments.podman import PodmanSession
from alphadiana.results.store import ResultStore
from alphadiana.scorer.base import ScoreResult

UPSTREAM_REVISION = "0d932b690670a7e544388ad362e9876c8bd256a0"


def make_defective_candidate(reference: str) -> tuple[str, str]:
    pattern = re.compile(
        r"    bool Delete\(uint64_t key\) override \{\n.*?\n    \}", re.DOTALL
    )
    if len(pattern.findall(reference)) != 1:
        raise ValueError("Pinned reference Delete method was not found exactly once")
    candidate = pattern.sub(
        """    bool Delete(uint64_t key) override {
        std::lock_guard<std::mutex> lk(mu_);
        return map_.find(key) != map_.end();
    }""",
        reference,
    )
    mutant = pattern.sub(
        """    bool Delete(uint64_t key) override {
        std::lock_guard<std::mutex> lk(mu_);
        return false;
    }""",
        reference,
    )
    return candidate, mutant


def persist_failure(
    output: Path,
    store: ResultStore,
    manifest: dict,
    logs: dict[str, str],
    error: Exception,
) -> None:
    """Keep partial command evidence when a transport or input check fails."""
    if isinstance(error, VerificationError):
        logs = {**logs, **error.logs}
    failure = {"error_type": type(error).__name__, "error": str(error)}
    summary = {
        **manifest,
        "decision": {"outcome": "invalid_run", "reason": "verification_interrupted"},
        "failure": failure,
    }
    store.append_error(
        BenchmarkTask(
            "kvstore-controlled-cpu", "Controlled verification adapter smoke", None
        ),
        error=failure,
        response=AgentResponse(
            answer=None,
            finish_reason="error",
            metadata={"audit_cpu_smoke": summary},
            workspace_file_contents={
                **logs,
                "audit/failure.json": json.dumps(failure, indent=2),
            },
        ),
    )
    (output / "summary.json").write_text(json.dumps(summary, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    upstream = args.upstream.resolve()
    revision = subprocess.check_output(
        ["git", "-C", str(upstream), "rev-parse", "HEAD"], text=True
    ).strip()
    dirty = subprocess.check_output(
        [
            "git",
            "-C",
            str(upstream),
            "status",
            "--porcelain",
            "--untracked-files=all",
            "--",
            "skydiscover/synthesize",
        ],
        text=True,
    )
    if revision != UPSTREAM_REVISION or dirty:
        raise ValueError("Use the exact clean issue-pinned SkySynth source checkout")
    if not re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", args.image):
        raise ValueError("Use an immutable local image ID, not a mutable tag")
    cli = PodmanCLI(default_timeout=45)
    if not cli.rootless() or not cli.image_exists(args.image):
        raise ValueError("A rootless Podman runtime with the pinned image is required")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    inputs = output / "inputs"
    synth = "skydiscover/synthesize"
    shutil.copytree(upstream / synth, inputs / "upstream" / synth)
    shutil.copy2(upstream / "LICENSE", inputs / "upstream" / "LICENSE")
    example = inputs / "upstream" / synth / "examples/single-machine-kvstore"
    (inputs / "tests").mkdir()
    (inputs / "interface").mkdir()
    shutil.copy2(
        example / "evaluator/kvstore_interface.h",
        inputs / "interface/kvstore_interface.h",
    )
    for name in ("test.sh", "crash_durability.cc"):
        shutil.copy2(example / "evaluator/tests" / name, inputs / "tests" / name)
    source = (example / "evaluator/reference_kvstore.cc").read_text()
    candidate, mutant = make_defective_candidate(source)
    for name, text in (
        ("reference.cc", source),
        ("candidate.cc", candidate),
        ("mutant.cc", mutant),
        (
            "restored.cc",
            "// Controlled restoration fixture, not model repair.\n" + source,
        ),
    ):
        (inputs / name).write_text(text)
    probe = Path(__file__).resolve().parents[2] / "tests/unit/audit/fixtures/delete_probe.cc"
    shutil.copy2(probe, inputs / "tests/delete_probe.cc")
    for path in inputs.rglob("*"):
        path.chmod(0o755 if path.is_dir() else 0o644)
    inputs.chmod(0o755)
    container = f"diana-audit-cpu-{uuid.uuid4().hex}"
    logs: dict[str, str] = {}
    store = ResultStore(str(output / "results"), "cpu-verifier")
    manifest = {
        "kind": "controlled_cpu_verifier_smoke",
        "upstream_revision": revision,
        "image": args.image,
        "model_calls": 0,
        "model_generated": False,
        "initial_test": "upstream crash_durability.cc (unchanged, 50000 keys)",
        "scope": "checkpoint durability and a single-key Delete probe; no throughput claim",
        "resource_limits": {
            "network": "none",
            "gpu": False,
            "root_filesystem": "read_only",
            "tmpfs_bytes": 536870912,
            "per_process_cpu_seconds": 45,
            "aggregate_cpu_memory_pids_cgroup_limits": False,
        },
    }
    store.save_manifest(manifest)
    try:
        created = cli.run(
            args.image,
            name=container,
            detach=True,
            entrypoint="/bin/sleep",
            command=["300"],
            user="1000:1000",
            workdir="/workspace",
            network="none",
            volumes=[f"{inputs}:/workspace:ro"],
            env={"PYTHONDONTWRITEBYTECODE": "1", "HOME": "/tmp"},
            extra_args=[
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--pids-limit=0",
                "--ulimit=cpu=45:45",
                "--ulimit=nofile=256:256",
                "--tmpfs=/tmp:rw,size=512m,mode=1777",
            ],
        )
        session = PodmanSession(
            runtime=cli,
            container_id=created.stdout.strip(),
            image=args.image,
            config={"exec_timeout": 90},
            workspace="/workspace",
        )
        common = {
            "session": session,
            "upstream_root": "upstream",
            "interface": "interface",
            "timeout_sec": 30,
        }
        initial = {}
        for name in ("reference", "candidate", "restored"):
            run = run_kvstore_test(
                **common,
                test="tests/crash_durability.cc",
                implementation=f"{name}.cc",
                evidence_prefix=f"audit/initial/{name}",
            )
            initial[name] = run.evidence
            logs.update(run.logs)
        probes = {}
        for name in ("reference", "candidate", "restored"):
            run = run_kvstore_test(
                **common,
                test="tests/delete_probe.cc",
                implementation=f"{name}.cc",
                evidence_prefix=f"audit/probe/{name}",
            )
            probes[name] = run.evidence
            logs.update(run.logs)
        regression = validate_kvstore_regression(
            **common,
            test="tests/delete_probe.cc",
            reference="reference.cc",
            candidate="candidate.cc",
            mutants=("mutant.cc",),
            evidence_prefix="audit/regression",
        )
        logs.update(regression.logs)
        finding = FindingEvidence(
            candidate_digest=probes["candidate"].subject_digest,
            reference_digest=probes["reference"].subject_digest,
            requirement_id="api.operations.Delete",
            expected="Read returns false after deleting an existing key.",
            observed="Read returns true after Delete reports success.",
            reproduction=tuple(json.loads(logs[probes["candidate"].log_ref])["argv"]),
            probe=probes["candidate"],
            regression=regression.evidence,
        )
        decision = assess_finding(finding)
        summary = {
            **manifest,
            "initial": {k: asdict(v) for k, v in initial.items()},
            "probes": {k: asdict(v) for k, v in probes.items()},
            "finding": asdict(finding),
            "decision": asdict(decision),
        }
        task = BenchmarkTask(
            "kvstore-controlled-cpu", "Controlled verification adapter smoke", None
        )
        for version, name in (("v0", "candidate"), ("v1", "restored")):
            baseline = initial[name]
            response = AgentResponse(
                answer=f"{name}.cc",
                finish_reason="completed",
                metadata={
                    "audit_cpu_smoke": summary,
                    "candidate_id": version,
                    "candidate_digest": probes[name].subject_digest,
                    "parent_candidate_id": None if version == "v0" else "v0",
                    "restoration_is_model_generated": False,
                },
                workspace_file_contents={
                    **logs,
                    f"audit/candidates/{version}.cc": (
                        inputs / f"{name}.cc"
                    ).read_text(),
                },
            )
            passed = baseline.status == "passed"
            score = ScoreResult(
                correct=passed,
                score=float(passed),
                predicted=baseline.status,
                expected="passed",
                metadata={"scope": manifest["initial_test"]},
            )
            store.append(task, response, score)
        (output / "summary.json").write_text(json.dumps(summary, indent=2))
        print(
            json.dumps(
                {
                    "output": str(output),
                    "decision": asdict(decision),
                    "initial": {k: v.status for k, v in initial.items()},
                    "probes": {k: v.status for k, v in probes.items()},
                    "model_calls": 0,
                },
                indent=2,
            )
        )
        valid = (
            all(v.status == "passed" for v in initial.values())
            and probes["reference"].status == probes["restored"].status == "passed"
            and decision.outcome == "confirmed_violation"
        )
        return 0 if valid else 1
    except Exception as exc:
        persist_failure(output, store, manifest, logs, exc)
        raise
    finally:
        cli.rm(container, force=True, ignore_missing=True, check=False, timeout=20)


if __name__ == "__main__":
    raise SystemExit(main())
