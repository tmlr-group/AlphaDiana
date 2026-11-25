from __future__ import annotations

from dataclasses import replace
from importlib.resources import files
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import yaml

from alphadiana.scorer.bio import load_packaged_bio_grading_config
from alphadiana.scorer.bio.models import EvaluationKey
from alphadiana.scorer.bio.sandbox import PodmanEvaluationSandbox
from alphadiana.data_preprocess.bio.perturbhd.contracts import (
    PerturbHDEvaluatorBinding,
    PerturbHDFreezeUnit,
    PerturbHDTaskBinding,
)
from alphadiana.data_preprocess.bio.perturbhd.dataloader import (
    PerturbHDDatasetConfig,
    PerturbHDTask,
    load_perturbhd_dataset_config,
    load_perturbhd_tasks,
)
from alphadiana.data_preprocess.bio.perturbhd.evaluator import (
    build_final_evaluator,
    build_validation_evaluator,
)
from alphadiana.data_preprocess.bio.task_package import TaskPackage

SHA_A = f"sha256:{'a' * 64}"
SHA_B = f"sha256:{'b' * 64}"
IMAGE = f"registry.example/perturbhd@sha256:{'c' * 64}"


def _package(*, budget_fraction: float = 0.05) -> TaskPackage:
    return TaskPackage(
        task_id="unit-1",
        upstream_revision="36620ca45f18fb088dd894cea5336744524dff0a",
        split="simulation-seed-1",
        evaluation_index=(EvaluationKey("IRF1", "P1"), EvaluationKey("STAT1", "P1")),
        evaluator_contract_digest=SHA_A,
        datasets=("nadig_hepg2_essential_full",),
        budget_fraction=budget_fraction,
    )


def _task(binding: PerturbHDEvaluatorBinding) -> PerturbHDTask:
    frozen = PerturbHDFreezeUnit.model_construct(
        unit_id="unit-1",
        evaluator_binding_digest=binding.digest,
    )
    return PerturbHDTask(
        unit_id="unit-1",
        package=_package(),
        row_tokens=("0", "1"),
        freeze_unit=frozen,
        freeze_manifest_digest=SHA_A,
        source_registry_digest=SHA_B,
    )


def _write_binding(path: Path, binding: PerturbHDEvaluatorBinding) -> None:
    path.write_text(binding.model_dump_json(), encoding="utf-8")


def test_packaged_dataset_config_requires_a_resolved_freeze_root(tmp_path: Path) -> None:
    raw = yaml.safe_load(
        files("alphadiana.data_preprocess.bio.perturbhd").joinpath("perturbhd.yaml").read_text(encoding="utf-8")
    )
    with pytest.raises(ValueError, match="must be resolved"):
        PerturbHDDatasetConfig.from_mapping(raw, base_dir=tmp_path)

    raw["freeze_root"] = "freeze"
    config = PerturbHDDatasetConfig.from_mapping(raw, base_dir=tmp_path)
    assert config.freeze_root == (tmp_path / "freeze").resolve()

    resolved = tmp_path / "perturbhd.yaml"
    resolved.write_text("type: perturbhd\nfreeze_root: freeze\n", encoding="utf-8")
    assert load_perturbhd_dataset_config(resolved) == config


@pytest.mark.parametrize("sentinel", ["???", Path("???"), "  "])
def test_dataset_config_rejects_unresolved_sentinels(tmp_path: Path, sentinel: object) -> None:
    with pytest.raises(ValueError, match="must be resolved"):
        PerturbHDDatasetConfig.from_mapping(
            {"type": "perturbhd", "freeze_root": sentinel},
            base_dir=tmp_path,
        )


def test_dataloader_returns_one_task_per_frozen_unit(tmp_path: Path) -> None:
    package = _package()
    frozen_units = tuple(
        PerturbHDFreezeUnit.model_construct(unit_id=f"unit-{index}") for index in range(12)
    )
    manifest = SimpleNamespace(units=frozen_units, digest=SHA_A, source_registry_digest=SHA_B)
    binding = PerturbHDTaskBinding.model_construct(unit_id="unused")
    rows = ({"row_id": "0"}, {"row_id": "1"})

    with (
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.dataloader.load_ready_freeze",
            return_value=manifest,
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.dataloader.load_contract",
            return_value=binding,
        ),
        patch(
            "alphadiana.data_preprocess.bio.perturbhd.dataloader.resolve_ready_task_handoff",
            return_value=(package, rows),
        ),
    ):
        tasks = load_perturbhd_tasks(PerturbHDDatasetConfig(tmp_path))

    assert len(tasks) == 12
    assert tuple(task.unit_id for task in tasks) == tuple(f"unit-{index}" for index in range(12))
    assert all(task.row_tokens == ("0", "1") for task in tasks)
    assert all(task.freeze_manifest_digest == SHA_A for task in tasks)
    assert all(task.source_registry_digest == SHA_B for task in tasks)


def test_dataloader_refuses_non_ready_freeze(tmp_path: Path) -> None:
    with patch(
        "alphadiana.data_preprocess.bio.perturbhd.dataloader.load_ready_freeze",
        side_effect=ValueError("PerturbHD freeze decision is not Ready"),
    ):
        with pytest.raises(ValueError, match="not Ready"):
            load_perturbhd_tasks(PerturbHDDatasetConfig(tmp_path))


def test_evaluator_factories_bind_ready_digest_before_podman(tmp_path: Path) -> None:
    binding = PerturbHDEvaluatorBinding(
        evaluator_contract_digest=SHA_A,
        grading_config_digest=load_packaged_bio_grading_config().digest,
        image_reference=IMAGE,
    )
    binding_path = tmp_path / "evaluator_binding.json"
    _write_binding(binding_path, binding)
    task = _task(binding)
    config = load_packaged_bio_grading_config()

    validator = build_validation_evaluator(task, binding_path, config=config)
    final = build_final_evaluator(task, binding_path, tmp_path / "ledger", config=config)

    assert validator.sandbox.image == IMAGE
    assert validator.token_to_key == dict(
        zip(task.row_tokens, task.package.evaluation_index, strict=True)
    )
    assert final.runner.image == IMAGE
    assert not final.ledger.consumed(final.scope)


def test_evaluator_factory_refuses_binding_or_metric_drift(tmp_path: Path) -> None:
    binding = PerturbHDEvaluatorBinding(
        evaluator_contract_digest=SHA_A,
        grading_config_digest=load_packaged_bio_grading_config().digest,
        image_reference=IMAGE,
    )
    binding_path = tmp_path / "evaluator_binding.json"
    _write_binding(binding_path, binding)
    config = load_packaged_bio_grading_config()

    wrong_frozen = replace(
        _task(binding),
        freeze_unit=PerturbHDFreezeUnit.model_construct(
            unit_id="unit-1",
            evaluator_binding_digest=SHA_B,
        ),
    )
    with pytest.raises(ValueError, match="does not match the Ready freeze"):
        build_validation_evaluator(wrong_frozen, binding_path, config=config)

    drifted = replace(_task(binding), package=_package(budget_fraction=0.10))
    with pytest.raises(ValueError, match="metrics do not match"):
        build_validation_evaluator(drifted, binding_path, config=config)

    wrong_config_binding = PerturbHDEvaluatorBinding(
        evaluator_contract_digest=SHA_A,
        grading_config_digest=SHA_B,
        image_reference=IMAGE,
    )
    _write_binding(binding_path, wrong_config_binding)
    with pytest.raises(ValueError, match="does not match the Bio grading config"):
        build_validation_evaluator(
            _task(wrong_config_binding),
            binding_path,
            config=config,
        )


def test_task_to_protected_aggregate_smoke(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = load_packaged_bio_grading_config()
    binding = PerturbHDEvaluatorBinding(
        evaluator_contract_digest=SHA_A,
        grading_config_digest=config.digest,
        image_reference=IMAGE,
    )
    binding_path = tmp_path / "evaluator_binding.json"
    _write_binding(binding_path, binding)

    def aggregate_only(
        _sandbox: PodmanEvaluationSandbox,
        request: object,
    ) -> dict[str, object]:
        assert isinstance(request, dict)
        return {
            "schema_version": 1,
            "aggregates": {"validation": {"recall_at_budget": 0.5, "recall_at_fdr": 0.25}},
        }

    monkeypatch.setattr(PodmanEvaluationSandbox, "__call__", aggregate_only)
    result = build_validation_evaluator(_task(binding), binding_path, config=config)(
        ranking=("0", "1")
    )

    assert result["recall_at_budget"] == 0.5
    assert result["recall_at_fdr"] == 0.25
    assert result["sandboxed"] is True
