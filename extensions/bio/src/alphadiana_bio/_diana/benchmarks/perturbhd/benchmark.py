"""PerturbHD registration stays importable without optional scientific packages."""

from __future__ import annotations

import json
from pathlib import Path

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask
from alphadiana.benchmarks.registry import register_benchmark


def _check_saved_bio_inputs(config, tasks, contexts):
    """Compare cached public definitions and evaluator references by value."""
    from alphacore.storage import read_bytes

    from alphadiana.benchmarks.bio.content import compare_contents, require_json_content
    from alphadiana.results.status import is_valid_completed_record
    from alphadiana.results.store import ResultStore

    current = {task.task_id: (task, context) for task, context in zip(tasks, contexts)}
    store = ResultStore(config.output_dir, config.run_id)
    for record in store.load():
        if not is_valid_completed_record(record, scorer_name=config.scorer_name):
            continue
        try:
            task, context = current[record["task_id"]]
            previous_problem = json.loads(record["problem"])
            current_problem = json.loads(task.problem)
            require_json_content(
                json.dumps(current_problem["task"]).encode(), previous_problem["task"]
            )
            require_json_content(
                json.dumps(current_problem.get("expected_method")).encode(),
                previous_problem.get("expected_method"),
            )
            if context.entry.evaluator.kind == "constructed_fixture":
                approved_labels = Path(
                    record["score_metadata"]["fixture_label_reference"]
                )
                if approved_labels.samefile(
                    context.base / context.entry.evaluator.labels.path
                ):
                    raise ValueError(
                        "cached fixture needs an independent scored-label reference"
                    )
                compare_contents(
                    context.entry.evaluator.labels.read(context.base),
                    read_bytes(
                        approved_labels.parent, approved_labels.name, limit=32 * 1024**2
                    ),
                    kind="json",
                )
            compare_contents(
                context.entry.model_dump_json().encode(),
                record["task_metadata"]["bio_manifest_task_json"].encode(),
                kind="json",
            )
        except (KeyError, ValueError, TypeError, OSError, StopIteration):
            raise ValueError(
                "cached Bio task or evaluator inputs changed or lack their original values; use a new run_id"
            ) from None


def _task_problem(entry):
    from alphadiana.benchmarks.bio.score_artifact import CandidateScores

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
    def validate_resume(cls, config):
        from alphadiana.benchmarks.perturbhd.resume import validate_perturbhd_resume

        return validate_perturbhd_resume(config)


    @classmethod
    def validate_experiment_config(cls, config):
        from alphadiana.benchmarks.bio.manifest import task_context

        errors = []
        if config.scorer_name != "perturbhd":
            errors.append("PerturbHD requires its perturbhd scorer")
        try:
            tasks = cls().load_tasks(config.benchmark_config)
            contexts = [task_context(t) for t in tasks]
            _check_saved_bio_inputs(config, tasks, contexts)
            tool_session = config.agent_config.get("tool_session")
            # Pi and Apollo admit agent answers only through Diana's task-owned
            # MCP session; both need the operator's service and explicit grants.
            tool_agent = config.agent_name in {"pi", "apollo"}
            label = {"pi": "Pi", "apollo": "Apollo"}.get(config.agent_name)
            if (
                tool_agent
                and tool_session is None
                and any(c.entry.mcp_tool_grants for c in contexts)
            ):
                errors.append(f"{label} Bio task grants require an operator tool_session")
            if tool_agent and tool_session is not None:
                if not isinstance(tool_session, dict):
                    raise ValueError(f"{label} tool_session must be an object")
                allowed = set(tool_session.get("tool_ids", ()))
                for context in contexts:
                    grants = context.entry.mcp_tool_grants
                    if not grants or not set(grants) <= allowed:
                        errors.append(
                            f"{label} Bio tasks must explicitly grant a nonempty subset of the operator's MCP tools"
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
            if (
                protected
                and config.agent_name == "direct_bio"
                and config.agent_config.get("mode") == "gwas_prior"
            ):
                errors.append(
                    "synthetic GWAS prior requires a constructed PerturbHD fixture"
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
        from alphadiana.benchmarks.bio.manifest import load_contexts
        from alphadiana.benchmarks.bio.score_artifact import BoundFile

        if set(config) != {"manifest"}:
            raise ValueError("PerturbHD benchmark requires one content-bound manifest")
        try:
            binding = BoundFile.model_validate_json(json.dumps(config["manifest"]))
        except (ValueError, TypeError):
            raise ValueError("invalid bound Bio manifest reference") from None
        path = (Path.cwd() / binding.path).resolve()
        reference = (
            (Path.cwd() / binding.reference_path).resolve()
            if binding.reference_path is not None
            else None
        )
        binding = binding.model_copy(
            update={
                "path": str(path),
                "reference_path": str(reference) if reference is not None else None,
            }
        )
        return [
            BenchmarkTask(
                task_id=c.entry.public.unit_id,
                problem=_task_problem(c.entry),
                ground_truth="bio-answer:" + c.entry.public.digest,
                metadata={
                    "category": c.entry.public.cell_context,
                    "bio_manifest": binding.model_dump(mode="json"),
                    "bio_manifest_task_json": c.entry.model_dump_json(),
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
        from alphadiana.benchmarks.bio.manifest import task_context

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
