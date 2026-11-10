"""Import a locked Apollo paired run without importing or rerunning Apollo."""

from __future__ import annotations

import json
from pathlib import Path

from .score_artifact import (
    BioMethod,
    BioPublicTask,
    BoundFile,
    CandidateScore,
    CandidateScores,
    canonical_digest,
)


def _locked_file(root: Path, relative: str, sha256: str) -> bytes:
    path = root / relative
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Apollo artifact reference escapes its run directory")
    return BoundFile(path=str(path), sha256="sha256:" + sha256).read(Path("/"))


def import_apollo_run(
    public: BioPublicTask, binding: BoundFile, base: Path
) -> CandidateScores:
    """Project one complete agent_state unit from prediction-lock v2."""
    root = (base / binding.path).resolve().parent
    try:
        lock = json.loads(binding.read(base))
        if lock["schema_version"] != 2 or lock["status"] != "complete":
            raise ValueError(
                "Apollo candidate scores require a complete v2 prediction lock"
            )
        preflight = json.loads(
            _locked_file(root, "preflight.json", lock["preflight_sha256"])
        )
        if preflight["status"] != "preflight_passed":
            raise ValueError("Apollo preflight did not complete")
        units = [u for u in preflight["units"] if u["unit_id"] == public.unit_id]
        if len(units) != 1:
            raise ValueError("Apollo lock does not identify exactly one matching unit")
        unit = units[0]
        decision_ref = unit["readout_precheck"]
        if lock["readout_prechecks"][public.unit_id] != decision_ref:
            raise ValueError("Apollo precheck reference changed")
        decision = json.loads(
            _locked_file(root, decision_ref["path"], decision_ref["sha256"])
        )
        if (
            decision["schema_version"] != 1
            or decision["disposition"] != "Ready"
            or canonical_digest(decision) != decision_ref["decision_digest"]
            or decision["spec_digest"] != canonical_digest(decision["spec"])
            or decision_ref["spec_digest"] != decision["spec_digest"]
        ):
            raise ValueError("Apollo saved decision is not matching Ready evidence")
        identity = decision["spec"]["binding"]
        model = unit["binding"]["model_spec"]
        if (
            identity["task_id"] != public.unit_id
            or identity["task_package_digest"] != public.task_package_digest
            or identity["split_digest"] != public.split_digest
            or identity["cell_context"] != public.cell_context
            or identity["checkpoint_sha256"] != "sha256:" + model["checkpoint_sha256"]
            or identity["model_spec_digest"]
            != "sha256:" + unit["binding"]["runtime_binding"]["model_spec_digest"]
            or identity["readout_sha256"] != "sha256:" + unit["files"]["readout"]
            or identity["control_sha256"] != "sha256:" + unit["files"]["basal"]
            or identity["predicted_cells_per_candidate"]
            != preflight["recipe"]["state"]["scout_cells_per_candidate"]
            or identity["control_cells"]
            != preflight["recipe"]["state"]["controls_per_call"]
        ):
            raise ValueError(
                "Apollo method/task identities do not match the selected Bio task"
            )
        values = {}
        seed = preflight["recipe"]["dataset"]["repeat_seed"]
        for entry in lock["episodes"]:
            episode = entry["episode"]
            if episode[0] != public.unit_id or episode[2] != "agent_state":
                continue
            if (
                len(episode) != 4
                or episode[1] not in public.target_ids
                or episode[1] in values
                or episode[3] != seed
            ):
                raise ValueError("Apollo episode identity is invalid or duplicated")
            if entry["directory"] != canonical_digest(episode)[7:]:
                raise ValueError("Apollo episode directory identity mismatch")
            folder = "episodes/" + entry["directory"]
            receipt = json.loads(
                _locked_file(root, folder + "/receipt.json", entry["receipt_sha256"])
            )
            if receipt["status"] != "completed" or receipt["episode"] != episode:
                raise ValueError("Apollo episode did not complete")
            scores = json.loads(
                _locked_file(root, folder + "/scores.json", receipt["scores_sha256"])
            )
            if not isinstance(scores, dict) or tuple(scores) != public.candidate_ids:
                raise ValueError(
                    "Apollo scores do not cover the ordered full candidate axis"
                )
            values[episode[1]] = scores
        if set(values) != set(public.target_ids):
            raise ValueError("Apollo scores do not cover every task target")
        return CandidateScores(
            task_digest=public.digest,
            candidate_ids=public.candidate_ids,
            target_ids=public.target_ids,
            method=BioMethod(
                kind="state",
                name="apollo_agent_state",
                source_revision="apollo-lock:" + binding.sha256,
                checkpoint_sha256=identity["checkpoint_sha256"],
                model_spec_digest=identity["model_spec_digest"],
                readout_sha256=identity["readout_sha256"],
                feature_axis_digest=canonical_digest(identity["feature_ids"]),
                control_digest=identity["control_sha256"],
                control_label=identity["control_label"],
                predicted_cells_per_candidate=identity["predicted_cells_per_candidate"],
                control_cells=identity["control_cells"],
                precheck_digest=decision_ref["decision_digest"],
            ),
            scores=tuple(
                CandidateScore(pert=c, pheno=t, hit_score=values[t][c])
                for c, t in public.evaluation_index
            ),
        )
    except (KeyError, TypeError, IndexError):
        raise ValueError("invalid locked Apollo run structure") from None
