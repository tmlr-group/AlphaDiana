"""Import a locked Apollo paired run without importing or rerunning Apollo."""

from __future__ import annotations

import json
import re
from pathlib import Path

from alphadiana.benchmarks.bio.content import (
    APOLLO_CAPTURE_MAX_BYTES,
    APOLLO_EPISODE_MAX_BYTES,
    read_json_values,
    require_json_values,
    same_json_values,
)
from alphadiana.benchmarks.bio.score_artifact import (
    BioMethod,
    BioPublicTask,
    CandidateScore,
    CandidateScores,
    canonical_digest,
)
from alphadiana.data_preprocess.bio.state_readout_precheck import (
    EvidenceFile,
    StateReadoutPrecheckDecision,
)


def _locked_file(
    root: Path, relative: str, expected: object, *, limit=32 * 1024**2
) -> bytes:
    from alphacore.storage import read_bytes

    path = root / relative
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Apollo artifact reference escapes its run directory")
    payload = read_bytes(root, relative, limit=limit)
    require_json_values(payload, expected)
    return payload


def import_apollo_run(
    public: BioPublicTask, binding: EvidenceFile, base: Path
) -> CandidateScores:
    """Project one complete unit from a lock carrying actual captured contents."""
    root = (base / binding.path).resolve().parent
    try:
        if binding.format != "json":
            raise ValueError("Apollo capture requires JSON format")
        lock = read_json_values(binding.read(base, max_bytes=APOLLO_CAPTURE_MAX_BYTES))
        if (
            lock["schema_version"] != 2
            or type(lock.get("content_version")) is bool
            or lock.get("content_version") != 1
            or lock["status"] != "complete"
        ):
            raise ValueError(
                "Apollo candidate scores require a complete content-based v2 prediction lock"
            )
        capture_revision = lock.get("capture_revision")
        if (
            not isinstance(capture_revision, str)
            or re.fullmatch(r"[0-9a-f]{32}", capture_revision) is None
        ):
            raise ValueError(
                "Apollo content capture requires its published revision ID"
            )
        preflight = read_json_values(
            _locked_file(
                root,
                "preflight.json",
                lock["preflight_content"],
                limit=APOLLO_CAPTURE_MAX_BYTES,
            )
        )
        if preflight["status"] != "preflight_passed":
            raise ValueError("Apollo preflight did not complete")
        units = [u for u in preflight["units"] if u["unit_id"] == public.unit_id]
        if len(units) != 1:
            raise ValueError("Apollo lock does not identify exactly one matching unit")
        unit = units[0]
        decision_ref = unit["readout_precheck"]
        if not same_json_values(
            lock["readout_prechecks"][public.unit_id], decision_ref
        ):
            raise ValueError("JSON content differs from its approved reference")
        decision_payload = _locked_file(
            root, decision_ref["path"], decision_ref["decision"]
        )
        decision = json.loads(decision_payload)
        admitted = StateReadoutPrecheckDecision.model_validate_json(decision_payload)
        if admitted.disposition != "Ready":
            raise ValueError("Apollo saved decision is not matching Ready evidence")
        if set(admitted.spec.train_ids) != set(public.train_ids) or set(
            admitted.spec.target_ids
        ) != set(public.target_ids):
            raise ValueError(
                "Apollo readout TRAIN or target populations differ from the selected task"
            )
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
            folder = "episodes/" + entry["directory"]
            receipt = read_json_values(
                _locked_file(
                    root,
                    folder + "/receipt.json",
                    entry["receipt_content"],
                    limit=APOLLO_EPISODE_MAX_BYTES,
                )
            )
            if receipt["status"] != "completed" or receipt["episode"] != episode:
                raise ValueError("Apollo episode did not complete")
            scores = json.loads(
                _locked_file(
                    root,
                    folder + "/scores.json",
                    entry["scores_content"],
                    limit=APOLLO_EPISODE_MAX_BYTES,
                )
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
                source_revision="apollo-lock:" + capture_revision,
                checkpoint_sha256=identity["checkpoint_sha256"],
                model_spec_digest=identity["model_spec_digest"],
                readout_sha256=identity["readout_sha256"],
                feature_axis_digest=canonical_digest(identity["feature_ids"]),
                control_digest=identity["control_sha256"],
                control_label=identity["control_label"],
                predicted_cells_per_candidate=identity["predicted_cells_per_candidate"],
                control_cells=identity["control_cells"],
                precheck_digest=admitted.digest,
                feature_ids=tuple(identity["feature_ids"]),
                precheck_decision_json=admitted.model_dump_json(),
            ),
            scores=tuple(
                CandidateScore(pert=c, pheno=t, hit_score=values[t][c])
                for c, t in public.evaluation_index
            ),
        )
    except (KeyError, TypeError, IndexError):
        raise ValueError("invalid locked Apollo run structure") from None
