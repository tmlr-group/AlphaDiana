"""Content-bound Bio manifests with public task projection and opaque answer IDs."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError, model_validator

from alphadiana.benchmarks.base import BenchmarkTask
from alphadiana.benchmarks.bio.content import ContentReference as EvidenceFile
from alphadiana.benchmarks.bio.score_artifact import (
    BioMethod,
    BioPublicTask,
    BoundFile,
    Name,
    Strict,
)


class FixtureEvaluator(Strict):
    kind: Literal["constructed_fixture"]
    synthetic: Literal[True]
    labels: BoundFile


class ProtectedEvaluator(Strict):
    kind: Literal["protected"]
    freeze_root: str
    ledger_root: str


class BioManifestTask(Strict):
    public: BioPublicTask
    evaluator: FixtureEvaluator | ProtectedEvaluator = Field(discriminator="kind")
    precheck_spec: EvidenceFile | None = None
    precheck_decision: EvidenceFile | None = None
    mcp_tool_grants: tuple[Name, ...] = ()
    agent_method: BioMethod | None = None

    @model_validator(mode="after")
    def unique_grants(self):
        if any(
            ref is not None and ref.format != "json"
            for ref in (self.precheck_spec, self.precheck_decision)
        ):
            raise ValueError(
                "Bio precheck specification and decision require JSON format"
            )
        if len(set(self.mcp_tool_grants)) != len(self.mcp_tool_grants):
            raise ValueError("Bio task MCP grants must be unique")
        if (self.agent_method is not None and self.agent_method.kind != "agent") or (
            self.mcp_tool_grants and self.agent_method is None
        ):
            raise ValueError("MCP Bio tasks require an explicit agent method identity")
        return self


class BioManifest(Strict):
    schema_version: Literal[1] = 1
    tasks: tuple[BioManifestTask, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_tasks(self):
        ids = [t.public.unit_id for t in self.tasks]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate Bio manifest task IDs")
        if len({t.evaluator.kind for t in self.tasks}) != 1:
            raise ValueError(
                "constructed fixtures and protected tasks require separate runs"
            )
        return self


@dataclass(frozen=True)
class BioContext:
    entry: BioManifestTask
    base: Path
    native_task: object | None = None
    evaluator_path: Path | None = None


def load_contexts(binding: BoundFile, base: Path) -> tuple[BioContext, ...]:
    try:
        manifest = BioManifest.model_validate_json(binding.read(base))
    except ValidationError:
        raise ValueError("invalid Bio manifest") from None
    directory = (base / binding.path).resolve().parent
    contexts = []
    for entry in manifest.tasks:
        native, evaluator_path = None, None
        if entry.evaluator.kind == "protected":
            from alphadiana.data_preprocess.bio.perturbhd import (
                PerturbHDSplitManifest,
                PerturbHDTaskBinding,
                load_contract,
            )
            from alphadiana.data_preprocess.bio.perturbhd.contracts import CELL_LINES
            from alphadiana.data_preprocess.bio.perturbhd.dataloader import (
                PerturbHDDatasetConfig,
                load_perturbhd_tasks,
            )

            root = (directory / entry.evaluator.freeze_root).resolve()
            tasks = {
                t.unit_id: t for t in load_perturbhd_tasks(PerturbHDDatasetConfig(root))
            }
            native = tasks.get(entry.public.unit_id)
            if native is None:
                raise ValueError("Bio manifest task is absent from the Ready freeze")
            unit = root / "units" / native.unit_id
            task_binding = load_contract(
                unit / "task_binding.json", PerturbHDTaskBinding
            )
            split = load_contract(
                unit / task_binding.split_manifest.path, PerturbHDSplitManifest
            )
            expected_index = tuple(
                (k.pert, k.pheno) for k in native.package.evaluation_index
            )
            p = entry.public
            if (
                p.task_package_digest != native.package.digest
                or p.split_digest != native.freeze_unit.split_manifest_digest
                or p.split_digest != split.digest
                or p.source_revision != native.package.upstream_revision
                or p.dataset_id != split.dataset_id
                or p.official_split != split.seed
                or p.cell_context != CELL_LINES[split.dataset_id].lower()
                or set(p.train_ids)
                != {m.perturbation for m in split.members if m.split == "train"}
                or p.evaluation_index != expected_index
            ):
                raise ValueError(
                    "Bio manifest public identity does not match the Ready freeze"
                )
            evaluator_path = unit / "private/evaluator-image/evaluator_binding.json"
        contexts.append(BioContext(entry, directory, native, evaluator_path))
    return tuple(contexts)


def task_context(task: BenchmarkTask) -> BioContext:
    binding = BoundFile.model_validate_json(json.dumps(task.metadata["bio_manifest"]))
    contexts = load_contexts(binding, Path("/"))
    for context in contexts:
        if context.entry.public.unit_id == task.task_id:
            from alphadiana.benchmarks.bio.content import compare_contents

            original = task.metadata.get("bio_manifest_task_json")
            if not isinstance(original, str):
                raise ValueError(
                    "Bio task lacks its admitted entry values; reload the task"
                )
            compare_contents(
                context.entry.model_dump_json().encode(), original.encode(), kind="json"
            )
            if task.ground_truth != "bio-answer:" + context.entry.public.digest:
                raise ValueError("opaque Bio answer binding changed")
            return context
    raise ValueError("Bio task is absent from its original manifest")
