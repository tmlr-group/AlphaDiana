"""Continuous Recall scoring through canonical protected PerturbHD evaluation."""

from __future__ import annotations

import json
from dataclasses import asdict

from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.registry import register_scorer

# Non-agent candidate scores are only admitted from the direct_bio execution
# that produced them. A model's free-text answer cannot claim another method's
# identity: answer text is subject-controlled, while this record is written by
# the Diana harness that ran the saved or deterministic method.
_DIRECT_EXECUTION_MODES = {
    "baseline": frozenset({"offline_train_mean", "offline_saved_artifact"}),
    "state": frozenset({"offline_saved_artifact"}),
    "gears": frozenset({"offline_gears", "offline_saved_artifact"}),
    "gwas_prior": frozenset({"offline_gwas_prior"}),
    "celloracle": frozenset({"offline_celloracle"}),
}


@register_scorer("perturbhd")
class PerturbHDScorer(Scorer):
    name = "perturbhd"

    def score_contract(self):
        return {
            "schema_version": 1,
            "kind": "continuous",
            "primary_metric": "recall_at_budget",
        }

    def setup(self, config):
        if (
            set(config) - {"allow_constructed_fixtures"}
            or type(config.get("allow_constructed_fixtures", False)) is not bool
        ):
            raise ValueError("perturbhd scorer accepts only allow_constructed_fixtures")
        self.allow_fixtures = config.get("allow_constructed_fixtures", False)

    def validate_task(self, task):
        from alphadiana.benchmarks.bio.manifest import task_context

        context = task_context(task)
        if context.entry.evaluator.kind == "constructed_fixture":
            if not self.allow_fixtures:
                raise ValueError(
                    "constructed fixture evaluation must be explicitly enabled"
                )
            context.entry.evaluator.labels.read(context.base)
        else:
            if "state_predict" in context.entry.mcp_tool_grants:
                # Admission precedes the agent and its MCP subprocess, rather
                # than waiting for final scores to discover missing evidence.
                self._state_decision(context)
            evaluator = self._protected_evaluator(context)
            if evaluator.ledger.consumed(evaluator.scope):
                raise ValueError("protected PerturbHD TEST scope was already consumed")

    @staticmethod
    def _protected_evaluator(context):
        from alphadiana.data_preprocess.bio.perturbhd.evaluator import (
            build_final_evaluator,
        )
        from alphadiana.scorer.bio import load_packaged_bio_grading_config

        return build_final_evaluator(
            context.native_task,
            context.evaluator_path,
            (context.base / context.entry.evaluator.ledger_root).resolve(),
            config=load_packaged_bio_grading_config(),
        )

    @staticmethod
    def _state_decision(context, method=None):
        """A saved formal STATE method retains its upstream readout admission."""
        entry, public = context.entry, context.entry.public
        if entry.precheck_spec is None or entry.precheck_decision is None:
            raise ValueError(
                "protected STATE scores require the saved readout precheck"
            )
        try:
            from alphadiana.data_preprocess.bio.state_readout_precheck import (
                StateReadoutPrecheckSpec,
                load_precheck_decision,
            )
        except ImportError:
            raise ValueError(
                "install the compatible Diana readout-precheck provider"
            ) from None
        spec_path = (context.base / entry.precheck_spec.path).resolve()
        spec = StateReadoutPrecheckSpec.model_validate_json(
            entry.precheck_spec.read(context.base)
        )
        if (
            set(spec.train_ids) != set(public.train_ids)
            or set(spec.target_ids) != set(public.target_ids)
            or (method is not None and spec.binding.feature_ids != method.feature_ids)
        ):
            raise ValueError("saved STATE readout membership or feature axis mismatch")
        identities = {
            "task_id": public.unit_id,
            "task_package_digest": public.task_package_digest,
            "split_digest": public.split_digest,
            "cell_context": public.cell_context,
        }
        if method is not None:
            identities.update(
                {
                    "checkpoint_sha256": method.checkpoint_sha256,
                    "model_spec_digest": method.model_spec_digest,
                    "readout_sha256": method.readout_sha256,
                    "control_sha256": method.control_digest,
                    "control_label": method.control_label,
                    "predicted_cells_per_candidate": method.predicted_cells_per_candidate,
                    "control_cells": method.control_cells,
                }
            )
        binding = spec.binding.model_copy(update=identities)
        decision = load_precheck_decision(
            context.base / entry.precheck_decision.path,
            expected_decision=json.loads(entry.precheck_decision.read(context.base)),
            expected_spec=spec,
            expected_binding=binding,
            evidence_base=spec_path.parent,
        )
        if method is not None:
            from alphadiana.data_preprocess.bio.state_readout_precheck import (
                require_json_content,
            )

            if method.precheck_decision_json is None:
                raise ValueError(
                    "saved STATE method requires its actual precheck decision"
                )
            require_json_content(
                decision.model_dump_json().encode(),
                json.loads(method.precheck_decision_json),
            )

    @staticmethod
    def _agent_session(context, response):
        receipt = response.metadata.get("mcp_tool_session", {})
        grants = list(context.entry.mcp_tool_grants)
        if (
            not grants
            or receipt.get("task_id") != context.entry.public.unit_id
            or receipt.get("tool_ids") != grants
            or receipt.get("status") != "closed"
            or not receipt.get("client_ready")
            or receipt.get("successful_calls", 0) < 1
        ):
            raise ValueError(
                "agent scores require a completed task-bound MCP session with successful evidence calls"
            )

    @staticmethod
    def _direct_execution(public, artifact, response):
        """Bind a non-agent method to its recorded direct_bio execution."""
        kind = artifact.method.kind
        metadata = response.metadata
        if (
            metadata.get("execution_mode") not in _DIRECT_EXECUTION_MODES[kind]
            or metadata.get("task_digest") != public.digest
            or metadata.get("method")
            != artifact.method.model_dump(
                mode="json", exclude={"precheck_decision_json"}
            )
        ):
            raise ValueError(
                f"{kind} scores require the matching direct_bio execution record; "
                "an agent answer cannot claim another method's identity"
            )

    def score(self, task, response):
        from alphadiana.benchmarks.bio.manifest import task_context
        from alphadiana.benchmarks.bio.score_artifact import (
            CandidateScores,
            train_mean_scores,
        )

        context = task_context(task)
        public = context.entry.public
        try:
            artifact = CandidateScores.model_validate_json(response.answer)
        except (ValueError, TypeError):
            raise ValueError("invalid candidate-score answer") from None
        if artifact.method.kind == "celloracle":
            if response.metadata.get(
                "execution_mode"
            ) != "offline_celloracle" or response.metadata.get(
                "method"
            ) != artifact.method.model_dump(mode="json"):
                raise ValueError(
                    "CellOracle scores require verified offline_celloracle execution"
                )
            if context.entry.evaluator.kind != "constructed_fixture":
                raise ValueError(
                    "protected PerturbHD requires a saved readout precheck; CellOracle requires a constructed PerturbHD fixture"
                )
        if (
            artifact.method.kind == "gwas_prior"
            and context.entry.evaluator.kind != "constructed_fixture"
        ):
            raise ValueError(
                "synthetic GWAS prior requires a constructed PerturbHD fixture"
            )
        self.validate_task(task)
        submission = artifact.submission(public)
        if artifact.method.kind == "agent" or "mcp_tool_session" in response.metadata:
            if artifact.method != context.entry.agent_method:
                raise ValueError(
                    "agent method must match the task's admitted method identity"
                )
            self._agent_session(context, response)
        baseline_artifact = train_mean_scores(public)
        if artifact.method.kind == "baseline" and artifact != baseline_artifact:
            raise ValueError(
                "baseline method identity and scores must match the declared TRAIN-mean protocol"
            )
        if artifact.method.kind != "agent":
            self._direct_execution(public, artifact, response)
        baseline = baseline_artifact.submission(public)
        mode = context.entry.evaluator.kind
        if mode == "constructed_fixture":
            # Explicit synthetic development lane. Real labels never enter this host path.
            from alphadiana.scorer.bio import evaluate_perturb_hd

            label_payload = context.entry.evaluator.labels.read(context.base)
            labels = json.loads(label_payload)
            if (
                not isinstance(labels, dict)
                or labels.get("synthetic") is not True
                or not isinstance(labels.get("rows"), list)
            ):
                raise ValueError(
                    "constructed labels require an explicit synthetic row bundle"
                )
            if any(
                not isinstance(r, dict) or set(r) != {"pert", "pheno", "hit"}
                for r in labels["rows"]
            ):
                raise ValueError(
                    "constructed labels require typed candidate/target rows"
                )
            keys = [
                (r.get("pert"), r.get("pheno"))
                for r in labels["rows"]
                if isinstance(r, dict)
            ]
            if len(keys) != len(set(keys)) or len(keys) != len(public.evaluation_index):
                raise ValueError(
                    "constructed labels do not uniquely cover the frozen index"
                )
            values = {(r["pert"], r["pheno"]): r["hit"] for r in labels["rows"]}
            initial = evaluate_perturb_hd(baseline, values)
            final = evaluate_perturb_hd(submission, values)
            from uuid import uuid4

            # Keep private fixture labels outside result rows and agent exports.
            # This independent snapshot lets resume compare what was scored.
            directory = context.base / "private" / "scored-labels"
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            fixture_reference = directory / (uuid4().hex + ".json")
            with fixture_reference.open("xb") as stream:
                stream.write(label_payload)
            fixture_reference.chmod(0o400)
            receipt = "constructed-fixture-not-protected-TEST"
        else:
            if artifact.method.kind == "gears":
                raise ValueError(
                    "protected GEARS scores require a qualified readout precheck contract"
                )
            if artifact.method.kind == "state" or (
                artifact.method.kind == "agent"
                and "state_predict" in context.entry.mcp_tool_grants
            ):
                self._state_decision(context, artifact.method)
            # Both methods share one canonical test-once invocation. Separate
            # benchmark runs cannot manufacture another claim for the same task.
            result = self._protected_evaluator(context).evaluate(
                initial=baseline, final=submission, controls={}
            )
            initial, final, receipt = result.initial, result.final, result.receipt
        metrics = {
            **asdict(final),
            **{"baseline_" + k: v for k, v in asdict(initial).items()},
        }
        return ScoreResult(
            correct=None,
            score=final.recall_at_budget,
            expected=task.ground_truth,
            predicted=artifact.model_dump(mode="json"),
            rationale="PerturbHD Recall metrics; binary correctness is not defined",
            metadata={
                "score_contract": self.score_contract(),
                "metrics": metrics,
                "evaluation_mode": mode,
                **(
                    {"fixture_label_reference": str(fixture_reference.resolve())}
                    if mode == "constructed_fixture"
                    else {}
                ),
                "receipt": receipt,
                "task_digest": public.digest,
                "method": artifact.method.model_dump(
                    mode="json", exclude={"precheck_decision_json"}
                ),
            },
        )

    def rescore(self, task, response, *, artifacts):
        from alphadiana.benchmarks.bio.manifest import task_context

        if task_context(task).entry.evaluator.kind != "constructed_fixture":
            raise ValueError(
                "protected PerturbHD is test-once; rescoring cannot repeat TEST evaluation"
            )
        return self.score(task, response)
