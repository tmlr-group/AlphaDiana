"""Score only the task's selected original tests, independently of audit findings."""

from __future__ import annotations

import hashlib
import time
from dataclasses import asdict

from alphadiana.audit.kvstore import VerificationError
from alphadiana.audit.verification import (
    UPSTREAM_REVISION,
    KvstoreVerifier,
    frozen_inputs,
    load_upstream,
)
from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.registry import register_scorer


def candidate_source(response):
    source = response.workspace_file_contents.get("candidate.cc")
    if (
        not isinstance(source, str)
        or not source.strip()
        or len(source.encode()) > 1024 * 1024
    ):
        raise ValueError("Expected exported UTF-8 candidate.cc, at most 1 MiB")
    return source


@register_scorer("skysynth_kvstore")
class KvstoreScorer(Scorer):
    requires_environment = True
    name = "skysynth_kvstore"

    def __init__(self):
        self.environment_logs = {}

    def setup(self, config):
        if set(config) - {"upstream_root", "image", "timeout_sec", "cgroup_limits"}:
            raise ValueError("Unknown skysynth_kvstore scorer configuration")
        self.timeout_sec = config.get("timeout_sec", 30)
        if type(self.timeout_sec) is not int or self.timeout_sec <= 0:
            raise ValueError("scorer.timeout_sec must be a positive integer")
        self.verifier = KvstoreVerifier(
            image=config["image"],
            upstream_files=load_upstream(config["upstream_root"]),
            upstream_revision=UPSTREAM_REVISION,
            cgroup_limits=config.get("cgroup_limits", True),
        )

    def validate_task(self, task):
        inputs = frozen_inputs(task)
        for name in (
            "evaluator/reference_kvstore.cc",
            "evaluator/kvstore_interface.h",
            "evaluator/tests/test.sh",
        ):
            if name not in inputs:
                raise ValueError(f"Missing frozen verifier input: {name}")
        if not task.metadata.get("kvstore_initial_tests"):
            raise ValueError("No selected original tests")
        self.environment_logs[task.task_id] = self.verifier.check_environment(task)

    def score(self, task, response, *, deadline=None):
        source = candidate_source(response)
        frozen_inputs(task)
        response.workspace_file_contents.update(
            self.environment_logs.get(task.task_id, {})
        )
        results = []
        try:
            for i, test in enumerate(task.metadata["kvstore_initial_tests"]):
                timeout = self.timeout_sec
                if deadline is not None:
                    timeout = min(timeout, int(deadline - time.monotonic() - 40))
                    if timeout < 1:
                        raise TimeoutError(
                            "total_time_exhausted during original re-evaluation"
                        )
                result = self.verifier.run(
                    task,
                    source,
                    None,
                    timeout_sec=timeout,
                    prefix=f"initial/{i}",
                    test=test,
                )
                response.workspace_file_contents.update(result.logs)
                results.append(asdict(result.evidence))
        except VerificationError as exc:
            response.workspace_file_contents.update(exc.logs)
            raise
        passed = all(r["status"] == "passed" for r in results)
        return ScoreResult(
            passed,
            float(passed),
            "original tests passed",
            [r["status"] for r in results],
            metadata={
                "scope": "selected_original_tests",
                "candidate_digest": hashlib.sha256(source.encode()).hexdigest(),
                "tests": list(task.metadata["kvstore_initial_tests"]),
                "executions": results,
                "environment": self.verifier.provenance,
            },
        )
