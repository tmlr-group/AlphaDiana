"""Disposable, read-only verification of frozen SkySynth-format C++ inputs."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import asdict, replace
from pathlib import Path

from alphadiana.audit.evidence import RegressionEvidence
from alphadiana.audit.kvstore import (
    RegressionRun,
    TestRun,
    VerificationError,
    _relative,
    compile_kvstore_source,
    run_kvstore_test,
    validate_kvstore_regression,
)
from alphadiana.harness.environments.podman import PodmanSandbox

UPSTREAM_REVISION = "0d932b690670a7e544388ad362e9876c8bd256a0"


def load_upstream(root: str) -> dict[str, str]:
    """Freeze tracked runtime sources from the clean issue-pinned checkout."""
    path = Path(root).expanduser().resolve()

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(path), *args], text=True, timeout=30
        )

    if (
        git("rev-parse", "HEAD").strip() != UPSTREAM_REVISION
        or git(
            "status",
            "--porcelain",
            "--untracked-files=all",
            "--",
            "skydiscover/synthesize",
            "LICENSE",
        ).strip()
    ):
        raise ValueError("Auditor requires the exact clean pinned SkySynth checkout")
    names = git(
        "ls-tree",
        "-r",
        "--name-only",
        "HEAD",
        "--",
        "skydiscover/synthesize",
        "LICENSE",
    ).splitlines()
    files = {}
    for name in names:
        file = path / name
        if file.is_symlink() or not file.is_file():
            raise ValueError("Upstream files must be regular files")
        # Examples/references are unnecessary in the verifier; role text stays available.
        if (
            name == "LICENSE"
            or "/workflow/" in name
            or "/spec/" in name
            and "/examples/" not in name
        ):
            try:
                files[name] = file.read_text(encoding="utf-8")
            except UnicodeError:
                continue
    for required in (
        "LICENSE",
        "skydiscover/synthesize/workflow/scripts/run_tests.py",
        "skydiscover/synthesize/workflow/scripts/validate_test.py",
        "skydiscover/synthesize/workflow/agents/2-synthesis-loop/auditor.md",
    ):
        if required not in files:
            raise ValueError(f"Missing upstream input: {required}")
    return files


def frozen_inputs(task) -> dict[str, str]:
    files = task.metadata.get("kvstore_inputs")
    if not isinstance(files, dict) or not files:
        raise ValueError("Audit requires a frozen SkySynth KV task")
    for name, value in files.items():
        _relative(name)
        if not isinstance(value, str):
            raise TypeError("KV inputs must be UTF-8 text")
    digests = {n: hashlib.sha256(c.encode()).hexdigest() for n, c in files.items()}
    if digests != task.metadata.get("kvstore_input_digests"):
        raise ValueError("Frozen task input digest mismatch")
    return dict(files)


class KvstoreVerifier:
    """Each test starts a fresh container, including reference vs candidate tests."""

    def __init__(self, *, image, upstream_files, upstream_revision, cgroup_limits=True):
        if not isinstance(image, str) or not re.fullmatch(
            r"(?:sha256:|[^\s]+@sha256:)[0-9a-f]{64}", image
        ):
            raise ValueError("Verifier image must be immutable")
        if type(cgroup_limits) is not bool:
            raise ValueError("cgroup_limits must be boolean")
        self.image = image
        self.upstream_files = dict(upstream_files)
        self.upstream_revision = upstream_revision
        self.cgroup_limits = cgroup_limits
        self._reference_objects = {}
        self.provenance = {
            "image": image,
            "upstream_revision": upstream_revision,
            "upstream_files_digest": hashlib.sha256(
                json.dumps(upstream_files, sort_keys=True).encode()
            ).hexdigest(),
            "aggregate_cgroup_limits": cgroup_limits,
        }

    @contextmanager
    def session(self, task, sources, probe, timeout_sec):
        files = frozen_inputs(task)
        staged = {
            "interface/kvstore_interface.h": files["evaluator/kvstore_interface.h"],
            "tests/test.sh": files["evaluator/tests/test.sh"],
            **sources,
        }
        staged.update(
            {
                "tests/" + n: files["evaluator/tests/" + n]
                for n in task.metadata["kvstore_initial_tests"]
            }
        )
        if probe is not None:
            staged["tests/audit_probe.cc"] = probe
        staged.update({"upstream/" + n: c for n, c in self.upstream_files.items()})
        with tempfile.TemporaryDirectory(prefix="diana-audit-") as temp:
            root = Path(temp)
            root.chmod(0o755)
            for name, content in staged.items():
                _relative(name)
                p = root / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(content.encode() if isinstance(content, str) else content)
                p.chmod(0o644)
            args = [
                f"--volume={root}:/workspace:ro",
                "--user=1000:1000",
                "--entrypoint=/bin/sleep",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--ulimit=cpu=60:60",
                "--ulimit=nofile=256:256",
                "--ulimit=nproc=128:128",
                "--tmpfs=/tmp:rw,size=512m,mode=1777",
            ]
            args += (
                ["--memory=1g", "--cpus=1", "--pids-limit=128"]
                if self.cgroup_limits
                else ["--pids-limit=0"]
            )
            sandbox = PodmanSandbox()
            sandbox.setup(
                {
                    "image": self.image,
                    "workdir": "/workspace",
                    "network": "none",
                    "env": {"PYTHONDONTWRITEBYTECODE": "1", "HOME": "/tmp"},
                    "extra_args": args,
                    "exec_timeout": timeout_sec + 5,
                    "startup_timeout": 30,
                    "stop_timeout": 0,
                    "command": [str(timeout_sec + 35)],
                }
            )
            session = None
            try:
                session = sandbox.create_session()
                yield session
            finally:
                if session is not None:
                    session.close()
                sandbox.teardown()

    def _reference(self, task):
        files = frozen_inputs(task)
        source = files["evaluator/reference_kvstore.cc"]
        key = (
            hashlib.sha256(source.encode()).hexdigest(),
            hashlib.sha256(files["evaluator/kvstore_interface.h"].encode()).hexdigest(),
        )
        if key in self._reference_objects:
            return self._reference_objects[key]
        with self.session(task, {"reference.cc": source}, None, 65) as session:
            command = (
                "timeout --kill-after=2 55 g++ -std=c++17 -O2 -Iinterface "
                "-c reference.cc -o /tmp/reference.o && base64 /tmp/reference.o"
            )
            result = session.execute(command)
            log_ref = "environment/reference-build.json"
            receipt = {
                "command": command,
                "session_id": session.session_id,
                "source_digest": key[0],
                "interface_digest": key[1],
                "image": self.image,
                "exit_code": result.exit_code,
                "stderr": result.stderr,
                "wall_time_sec": result.wall_time_sec,
            }
            if result.exit_code != 0:
                raise VerificationError(
                    "Trusted reference compilation failed",
                    {log_ref: json.dumps(receipt)},
                )
            obj = base64.b64decode(result.stdout.replace("\n", ""), validate=True)
            if not obj or len(obj) > 4 * 1024 * 1024:
                raise ValueError("Invalid compiled reference object")
            receipt["object_digest"] = hashlib.sha256(obj).hexdigest()
            value = (obj, {log_ref: json.dumps(receipt)})
            self._reference_objects[key] = value
            return value

    def check_environment(self, task):
        with self.session(task, {}, None, 10) as session:
            command = "command -v python3 && command -v bash && command -v timeout && command -v g++"
            result = session.execute(command)
            logs = {
                "environment/preflight.json": json.dumps(
                    {
                        "command": command,
                        "session_id": session.session_id,
                        **self.provenance,
                        **asdict(result),
                    }
                )
            }
            if result.exit_code != 0:
                raise VerificationError("Verifier toolchain preflight failed", logs)
            _, build_logs = self._reference(task)
            return {**logs, **build_logs}

    def run(
        self, task, candidate, probe, *, timeout_sec, prefix, reference=False, test=None
    ):
        logs = {}
        sources = {"candidate.cc": candidate}
        if reference:
            obj, logs = self._reference(task)
            sources = {"reference.o": obj}
        with self.session(task, sources, probe, timeout_sec + 4) as session:
            result = run_kvstore_test(
                session,
                upstream_root="upstream",
                test="tests/" + (test or "audit_probe.cc"),
                implementation="reference.o" if reference else "candidate.cc",
                interface="interface",
                timeout_sec=timeout_sec,
                evidence_prefix=prefix,
            )
            evidence = result.evidence
            if reference:
                # Build receipt binds the linked object to the frozen source identity.
                evidence = replace(
                    evidence,
                    subject_digest=hashlib.sha256(
                        frozen_inputs(task)["evaluator/reference_kvstore.cc"].encode()
                    ).hexdigest(),
                )
            return TestRun(evidence, {**logs, **result.logs})

    def compile_probe(self, task, probe, *, timeout_sec, prefix):
        with self.session(task, {}, probe, timeout_sec + 4) as session:
            return compile_kvstore_source(
                session,
                test="tests/audit_probe.cc",
                interface="interface",
                timeout_sec=timeout_sec,
                evidence_prefix=prefix,
            )

    def compile_candidate(self, task, candidate, *, timeout_sec, prefix):
        with self.session(
            task, {"candidate.cc": candidate}, None, timeout_sec + 4
        ) as session:
            return compile_kvstore_source(
                session,
                test="candidate.cc",
                interface="interface",
                timeout_sec=timeout_sec,
                evidence_prefix=prefix,
            )

    def regression(self, task, candidate, probe, mutant, *, timeout_sec, prefix):
        logs = {}
        try:
            runs = []
            for label, source, is_ref in [
                ("reference", candidate, True),
                ("candidate", candidate, False),
                ("mutant", mutant, False),
            ]:
                result = self.run(
                    task,
                    source,
                    probe,
                    timeout_sec=timeout_sec,
                    prefix=f"{prefix}/{label}",
                    reference=is_ref,
                )
                logs.update(result.logs)
                runs.append(result.evidence)
            # Independent subject verdicts above remain authoritative even if upstream's
            # wrapper accepts a mutant build failure or shares a temporary directory.
            obj, build_logs = self._reference(task)
            logs.update(build_logs)
            with self.session(
                task,
                {"candidate.cc": candidate, "mutant.cc": mutant, "reference.o": obj},
                probe,
                timeout_sec * 6 + 15,
            ) as session:
                accepted = validate_kvstore_regression(
                    session,
                    upstream_root="upstream",
                    test="tests/audit_probe.cc",
                    reference="reference.o",
                    candidate="candidate.cc",
                    mutants=("mutant.cc",),
                    interface="interface",
                    timeout_sec=timeout_sec,
                    evidence_prefix=f"{prefix}/upstream",
                )
                logs.update(accepted.logs)
            evidence = RegressionEvidence(
                runs[0].test_digest,
                runs[0],
                runs[1],
                (runs[2],),
                accepted.evidence.validator_exit_code,
                accepted.evidence.validator_log_ref,
            )
            return RegressionRun(evidence, logs)
        except VerificationError as exc:
            raise VerificationError(str(exc), {**logs, **exc.logs}) from exc
