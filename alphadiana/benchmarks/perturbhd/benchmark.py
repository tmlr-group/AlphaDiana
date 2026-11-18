"""PerturbHD registration stays importable without optional scientific packages."""

from __future__ import annotations

import json
from pathlib import Path

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.benchmarks.registry import register_benchmark


def _task_problem(entry):
    from alphadiana.bio.score_artifact import CandidateScores

    schema = CandidateScores.model_json_schema()
    for name, value in (
        ("task_digest", entry.public.digest),
        ("candidate_ids", list(entry.public.candidate_ids)),
        ("target_ids", list(entry.public.target_ids)),
    ):
        schema["properties"][name] = {"const": value}
    row = schema["$defs"]["CandidateScore"]["properties"]
    row["pert"]["enum"] = list(entry.public.candidate_ids)
    row["pheno"]["enum"] = list(entry.public.target_ids)
    schema["properties"]["scores"].update(
        minItems=len(entry.public.evaluation_index),
        maxItems=len(entry.public.evaluation_index),
    )
    expected_method = None
    if entry.agent_method is not None:
        expected_method = entry.agent_method.model_dump(mode="json", exclude_none=True)
        fields = schema["$defs"]["BioMethod"]["properties"]
        schema["properties"]["method"] = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                name: {"const": expected_method[name]}
                if name in expected_method
                else {"type": "null"}
                for name in fields
            },
            "required": list(expected_method),
        }
        schema.get("$defs", {}).pop("BioMethod", None)
    return json.dumps(
        {
            "task": entry.public.model_dump(mode="json"),
            "task_digest": entry.public.digest,
            "answer_protocol": "bio.candidate_scores.v1",
            "answer_schema": schema,
            **({"expected_method": expected_method} if expected_method else {}),
            "instruction": "Return one finite score for every ordered candidate/target pair; larger means more positive effect. Copy expected_method exactly when present; a backend's STATE evidence does not change the agent's method identity.",
        }
    )


@register_benchmark("perturbhd")
class PerturbHDBenchmark(Benchmark):
    name = "perturbhd"

    @classmethod
    def validate_experiment_config(cls, config):
        from alphadiana.bio.manifest import task_context

        errors = []
        if config.scorer_name != "perturbhd":
            errors.append("PerturbHD requires its perturbhd scorer")
        try:
            tasks = cls().load_tasks(config.benchmark_config)
            contexts = [task_context(t) for t in tasks]
            tool_session = config.agent_config.get("tool_session")
            if (
                config.agent_name == "pi"
                and tool_session is None
                and any(c.entry.mcp_tool_grants for c in contexts)
            ):
                errors.append("Pi Bio task grants require an operator tool_session")
            if config.agent_name == "pi" and tool_session is not None:
                if not isinstance(tool_session, dict):
                    raise ValueError("Pi tool_session must be an object")
                allowed = set(tool_session.get("tool_ids", ()))
                for context in contexts:
                    grants = context.entry.mcp_tool_grants
                    if not grants or not set(grants) <= allowed:
                        errors.append(
                            "Pi Bio tasks must explicitly grant a nonempty subset of the operator's MCP tools"
                        )
            protected = any(c.entry.evaluator.kind == "protected" for c in contexts)
            if (
                protected
                and config.agent_name == "direct_bio"
                and config.agent_config.get("mode") == "celloracle"
            ):
                errors.append(
                    "protected PerturbHD requires a saved readout precheck; CellOracle requires a constructed PerturbHD fixture"
                )
            if protected and (
                config.num_samples != 1 or config.task_retries != 0 or config.redo_all
            ):
                errors.append(
                    "protected PerturbHD uses one sample, no retries and no redo; retain its test-once ledger"
                )
        except (ValueError, OSError, KeyError) as exc:
            errors.append(str(exc))
        return errors

    def load_tasks(self, config):
        from alphadiana.bio.manifest import load_contexts
        from alphadiana.bio.score_artifact import BoundFile

        if set(config) != {"manifest"}:
            raise ValueError("PerturbHD benchmark requires one hash-bound manifest")
        try:
            binding = BoundFile.model_validate_json(json.dumps(config["manifest"]))
        except (ValueError, TypeError):
            raise ValueError("invalid bound Bio manifest reference") from None
        path = (Path.cwd() / binding.path).resolve()
        binding = binding.model_copy(update={"path": str(path)})
        return [
            BenchmarkTask(
                task_id=c.entry.public.unit_id,
                problem=_task_problem(c.entry),
                ground_truth="bio-answer:" + c.entry.public.digest,
                metadata={
                    "category": c.entry.public.cell_context,
                    "bio_manifest": binding.model_dump(mode="json"),
                    **(
                        {"mcp_tool_grants": list(c.entry.mcp_tool_grants)}
                        if c.entry.mcp_tool_grants
                        else {}
                    ),
                },
            )
            for c in load_contexts(binding, Path("/"))
        ]

    def default_scorer(self):
        return "perturbhd"

    def public_task(self, task):
        from alphadiana.bio.manifest import task_context

        entry = task_context(task).entry
        return BenchmarkTask(
            task.task_id,
            _task_problem(entry),
            None,
            {
                **{
                    k: task.metadata[k]
                    for k in ("sample_index", "execution_id")
                    if k in task.metadata
                },
                **(
                    {"mcp_tool_grants": list(entry.mcp_tool_grants)}
                    if entry.mcp_tool_grants
                    else {}
                ),
            },
            dict(task.attachments),
        )
