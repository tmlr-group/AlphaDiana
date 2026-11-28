"""Circle Packing with candidate-only containers and independent trusted scoring.

Uses the pinned upstream Python evaluator's geometry predicate and normalized
objective, but not its subprocess/pickle transport. Candidate-declared sums,
scores, executable objects and pickle payloads are never trusted or loaded.
"""

from __future__ import annotations

import hashlib
import importlib.util
import math

import numpy as np
from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.registry import ScorerRegistry

from alphacore.json_codec import canonical_json_bytes as canonical_bytes
from alphacore.containers import (
    ContainerOwnership,
    ContainerProgramConfig,
    ContainerRuntimeError,
    DockerPythonRunner,
)

from .skydiscover.problems import EvoXEvaluationError, _safe_path, _tree_digest, _verify_checkout

SCORER_NAME = "circle_packing_container"


def validated_arrays(value):
    """Accept only bounded primitive numeric data, never candidate objects."""
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError("run_packing must return [centers, radii, reported_sum]")
    centers, radii, _reported_sum = value
    if (
        not isinstance(centers, list)
        or len(centers) != 26
        or any(not isinstance(row, list) or len(row) != 2 for row in centers)
        or not isinstance(radii, list)
        or len(radii) != 26
    ):
        raise ValueError("Expected centers shape (26, 2) and radii shape (26,)")
    numbers = [number for row in centers for number in row] + radii
    if any(
        isinstance(number, bool)
        or not isinstance(number, (int, float))
        or not math.isfinite(number)
        for number in numbers
    ):
        raise ValueError("Circle coordinates and radii must contain only finite numbers")
    return np.asarray(centers, dtype=float), np.asarray(radii, dtype=float)


class CirclePackingContainerScorer(Scorer):
    name = SCORER_NAME

    def setup(self, config):
        if set(config) != {"container", "runtime_identity"}:
            raise ValueError("Container scorer requires container and preflight runtime_identity")
        self.runner = DockerPythonRunner(
            ContainerProgramConfig(**config["container"]),
            ownership=ContainerOwnership(
                namespace="hebe", label="org.alphahebe.container-owner",
                identity_schema="alphahebe.container-python.v1",
            ),
        )
        self.runtime_identity = config["runtime_identity"]
        if not isinstance(self.runtime_identity, dict) or not self.runtime_identity:
            raise ValueError("Container scorer requires a completed runtime preflight")

    def score(self, task, response):
        owner = response.metadata.get("container_owner")
        if not owner:
            raise EvoXEvaluationError(
                response, "container_owner", "Missing controlled container owner"
            )
        # The fixed source-submission harness carries exact source in answer;
        # do not heuristically parse Markdown or execute content to recover it.
        source = response.answer
        if not isinstance(source, str) or not source.strip():
            raise EvoXEvaluationError(response, "source", "No source program was submitted")
        try:
            root, revision = _verify_checkout(
                task.metadata["repository_path"], task.metadata["revision"]
            )
            evaluator_path = _safe_path(root, task.metadata["evaluator"], kind="evaluator")
            if (
                not evaluator_path.is_file()
                or _tree_digest(evaluator_path) != task.metadata["evaluator_digest"]
            ):
                raise ContainerRuntimeError("Pinned geometric evaluator changed")
            # Only trusted, clean, pinned repository code is imported here.
            spec = importlib.util.spec_from_file_location("hebe_circle_geometry", evaluator_path)
            geometry = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(geometry)
            runtime = self.runner.preflight(owner=owner)
            if canonical_bytes(runtime) != canonical_bytes(self.runtime_identity):
                raise ContainerRuntimeError("Container runtime differs from its declared preflight")
            result = self.runner.run(source, function="run_packing", owner=owner)
        except Exception as exc:
            raise EvoXEvaluationError(
                response, "container", f"Container evaluator failed ({type(exc).__name__})"
            ) from exc
        error = result.candidate_error
        valid = False
        total = 0.0
        packing_geometry = None
        if error is None:
            try:
                centers, radii = validated_arrays(result.value)
                # Bounded public execution evidence is useful even when the
                # geometry is invalid. Never propagate the declared sum or an
                # arbitrary candidate object into diagnostic feedback.
                packing_geometry = {"centers": centers.tolist(), "radii": radii.tolist()}
                # Match the official Python predicate (unit square, nonnegative
                # radii and 1e-6 overlap tolerance), then recompute the total.
                verdict = geometry.validate_packing(centers, radii)
                if not isinstance(verdict, (bool, np.bool_)):
                    raise ContainerRuntimeError(
                        "Configured geometry predicate did not return a boolean"
                    )
                valid = bool(verdict)
                if valid:
                    total = float(np.sum(radii))
                else:
                    error = (
                        "Packing violates unit-square, nonnegative-radius or overlap constraints"
                    )
            except (ValueError, TypeError, OverflowError) as exc:
                error = str(exc)
        score = total / 2.635 if valid else 0.0
        metrics = {
            "validity": float(valid),
            "sum_radii": total,
            "target_ratio": score,
            "combined_score": score,
            "eval_time": result.wall_seconds,
        }
        metadata = {
            "revision": revision,
            "evaluator_digest": task.metadata["evaluator_digest"],
            "backend": "candidate-container-trusted-host-geometry-v1",
            "container_runtime": runtime,
            "container_id": result.container_id,
            "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
            "metrics": metrics,
            "candidate_error_truncated": result.stderr_truncated,
        }
        if error:
            metadata["candidate_error"] = error
        if packing_geometry is not None:
            metadata["packing_geometry"] = packing_geometry
        return ScoreResult(valid, score, task.ground_truth, "<submitted source>", "", metadata)


ScorerRegistry.register(SCORER_NAME, CirclePackingContainerScorer)
