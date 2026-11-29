"""Load twelve label-free ranking tasks from one Ready PerturbHD freeze."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml

from alphadiana.data_preprocess.bio.task_package import TaskPackage

from .contracts import (
    PerturbHDFreezeUnit,
    PerturbHDTaskBinding,
    load_contract,
    resolve_ready_task_handoff,
)
from .freeze import load_ready_freeze


@dataclass(frozen=True, slots=True)
class PerturbHDDatasetConfig:
    """The one deployment-specific input required by the domain dataloader."""

    freeze_root: Path
    type: str = "perturbhd"

    @classmethod
    def from_mapping(
        cls,
        value: object,
        *,
        base_dir: Path | None = None,
    ) -> PerturbHDDatasetConfig:
        if not isinstance(value, Mapping) or set(value) != {"type", "freeze_root"}:
            raise ValueError("PerturbHD dataset config requires exactly type and freeze_root")
        if value["type"] != "perturbhd":
            raise ValueError("PerturbHD dataset config type must be 'perturbhd'")
        raw_root = value["freeze_root"]
        if not isinstance(raw_root, (str, Path)) or str(raw_root).strip() in {"", "???"}:
            raise ValueError("PerturbHD dataset freeze_root must be resolved")
        root = Path(raw_root).expanduser()
        if not root.is_absolute():
            root = (Path.cwd() if base_dir is None else Path(base_dir)) / root
        return cls(freeze_root=root.resolve())


@dataclass(frozen=True, slots=True)
class PerturbHDTask:
    """One complete public ranking task plus its protected-binding attestation."""

    unit_id: str
    package: TaskPackage
    row_tokens: tuple[str, ...]
    freeze_unit: PerturbHDFreezeUnit
    freeze_manifest_digest: str
    source_registry_digest: str


def load_perturbhd_tasks(config: PerturbHDDatasetConfig) -> tuple[PerturbHDTask, ...]:
    """Verify a Ready freeze and return its canonical twelve-unit task sequence."""

    if not isinstance(config, PerturbHDDatasetConfig):
        raise TypeError("config must be a PerturbHDDatasetConfig")
    root = config.freeze_root
    manifest = load_ready_freeze(
        root / "reports" / "freeze-decision.json",
        root / "reports" / "freeze-manifest.json",
    )
    tasks: list[PerturbHDTask] = []
    for frozen in manifest.units:
        unit_root = root / "units" / frozen.unit_id
        binding = load_contract(unit_root / "task_binding.json", PerturbHDTaskBinding)
        package, public_rows = resolve_ready_task_handoff(
            manifest,
            binding,
            root=unit_root,
        )
        tasks.append(
            PerturbHDTask(
                unit_id=frozen.unit_id,
                package=package,
                row_tokens=tuple(row["row_id"] for row in public_rows),
                freeze_unit=frozen,
                freeze_manifest_digest=manifest.digest,
                source_registry_digest=manifest.source_registry_digest,
            )
        )
    return tuple(tasks)


def load_perturbhd_dataset_config(path: Path) -> PerturbHDDatasetConfig:
    """Load one resolved external PerturbHD dataset recipe."""

    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"cannot read PerturbHD dataset config: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ValueError("PerturbHD dataset config is invalid YAML") from exc
    return PerturbHDDatasetConfig.from_mapping(raw, base_dir=path.parent)


__all__ = [
    "PerturbHDDatasetConfig",
    "PerturbHDTask",
    "load_perturbhd_dataset_config",
    "load_perturbhd_tasks",
]
