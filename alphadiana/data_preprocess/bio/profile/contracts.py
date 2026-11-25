"""Versioned public and trusted contracts for Bio expression-profile prediction.

Public contract imports intentionally depend only on the Python standard library
and Pydantic (no NumPy/SciPy runtime dependency).
"""

from __future__ import annotations

import hashlib
import importlib.resources
import json
import os
import re
import stat
import zipfile
from pathlib import Path
from typing import Annotated, BinaryIO, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = 1
CONTROL_TOKENS = frozenset({"ctrl", "non-targeting", "non_targeting", "control"})

DESStatus = Literal["enabled", "deferred"]
DESelectionMethod = Literal["ttest", "abs_delta"]

_DE_SELECTION_REFERENCES: dict[str, str] = {
    "ttest": "cell-gears==0.1.2:rank_genes_groups:t-test:rankby_abs",
    "abs_delta": "mean-profile:abs_delta:ascending_index_tiebreak",
}

PROFILE_DATASET_IDS = (
    "replogle_k562_essential",
    "replogle_rpe1_essential",
    "nadig_hepg2",
    "nadig_jurkat",
    "norman_k562",
)

PROFILE_CELL_LINES = {
    "replogle_k562_essential": "K562",
    "replogle_rpe1_essential": "RPE1",
    "nadig_hepg2": "HepG2",
    "nadig_jurkat": "Jurkat",
    "norman_k562": "K562",
}

PROFILE_SOURCE_BY_DATASET = {
    "replogle_k562_essential": "replogle-k562-essential",
    "replogle_rpe1_essential": "replogle-rpe1-essential",
    "nadig_hepg2": "nadig-hepg2",
    "nadig_jurkat": "nadig-jurkat",
    "norman_k562": "norman-k562",
}

# Fixed default seeds per dataset (Norman reuses norman_seed42; STATE cell lines share seed 42).
PROFILE_DEFAULT_SEEDS = {
    "replogle_k562_essential": 42,
    "replogle_rpe1_essential": 42,
    "nadig_hepg2": 42,
    "nadig_jurkat": 42,
    "norman_k562": 42,
}


def canonical_digest(value: object) -> str:
    """Compute a deterministic SHA-256 digest over canonical JSON."""
    payload = json.dumps(
        value,
        allow_nan=False,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def profile_evaluator_contract_digest(
    *,
    top_k_de: int = 20,
    de_selection_method: DESelectionMethod = "ttest",
    des_status: DESStatus = "deferred",
    de_exclude_dropouts: bool = False,
) -> str:
    """Compute the canonical evaluator contract digest for a declared DE/metric policy."""
    if isinstance(top_k_de, bool) or not isinstance(top_k_de, int) or top_k_de < 2:
        raise ValueError("top_k_de must be an integer >= 2")
    if de_selection_method not in _DE_SELECTION_REFERENCES:
        raise ValueError(f"unsupported de_selection_method: {de_selection_method!r}")
    if des_status not in ("enabled", "deferred"):
        raise ValueError(f"unsupported des_status: {des_status!r}")
    if not isinstance(de_exclude_dropouts, bool):
        raise TypeError("de_exclude_dropouts must be a bool")
    return canonical_digest(
        {
            "schema_version": 1,
            "track": "bio_profile_pred",
            "metrics": ("p_delta_top20", "all_gene_pearson", "mae", "pds", "des"),
            "top_k_de": top_k_de,
            "de_selection_reference": _DE_SELECTION_REFERENCES[de_selection_method],
            "de_exclude_dropouts": de_exclude_dropouts,
            "pds_distance": "l1",
            "pds_ties": "expected_rank",
            "des_status": des_status,
            "baselines": ("cell_mean", "train_mean"),
            "aggregation": "per_perturbation->macro_dataset->macro_cross_dataset",
        }
    )


PROFILE_EVALUATOR_CONTRACT_DIGEST = profile_evaluator_contract_digest()

_IMAGE_RE = re.compile(r"^[^\s@]+@sha256:[0-9a-f]{64}$")
_STREAM_CHUNK_BYTES = 1024 * 1024

StrictModel = ConfigDict(extra="forbid", frozen=True, strict=True, allow_inf_nan=False)
Digest = Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]
NonEmpty = Annotated[str, Field(pattern=r"^\S(?:.*\S)?$")]
ContractModel = TypeVar("ContractModel", bound=BaseModel)


class ProfileSourcePolicy(BaseModel):
    model_config = StrictModel

    cache: bool
    ci_download: bool
    redistribute: bool
    user_supplied: bool


class ProfileSourceEntry(BaseModel):
    model_config = StrictModel

    source_id: NonEmpty
    dataset_id: NonEmpty | None = None
    cell_line: NonEmpty | None = None
    role: Literal["raw-data", "split-resource"]
    uri: NonEmpty
    filename: NonEmpty
    expected_size: int = Field(gt=0)
    sha256: Digest
    inner_h5ad_sha256: Digest | None = None
    identity_status: Literal["verified", "unverified"]
    license_id: NonEmpty
    license_status: Literal["known", "unknown"]
    policy: ProfileSourcePolicy


class ProfileSourceRegistry(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1] = 1
    entries: tuple[ProfileSourceEntry, ...]

    @model_validator(mode="after")
    def _validate_entries(self) -> ProfileSourceRegistry:
        ids = [entry.source_id for entry in self.entries]
        if len(set(ids)) != len(ids):
            raise ValueError("source registry contains duplicate source_id values")
        seen_datasets: set[str] = set()
        for entry in self.entries:
            if entry.identity_status != "verified":
                raise ValueError(f"source registry entry {entry.source_id!r} must be verified")
            if entry.dataset_id is not None:
                if entry.dataset_id not in PROFILE_DATASET_IDS:
                    raise ValueError(f"unsupported profile dataset_id: {entry.dataset_id!r}")
                if entry.dataset_id in seen_datasets:
                    raise ValueError(
                        f"source registry contains duplicate dataset_id: {entry.dataset_id!r}"
                    )
                if entry.source_id != PROFILE_SOURCE_BY_DATASET[entry.dataset_id]:
                    raise ValueError(
                        f"source_id {entry.source_id!r} does not match dataset_id {entry.dataset_id!r}"
                    )
                if entry.cell_line != PROFILE_CELL_LINES[entry.dataset_id]:
                    raise ValueError(
                        f"cell_line {entry.cell_line!r} does not match dataset_id {entry.dataset_id!r}"
                    )
                if entry.role != "raw-data":
                    raise ValueError(
                        f"dataset source entry {entry.source_id!r} must have role='raw-data'"
                    )
                seen_datasets.add(entry.dataset_id)
            else:
                if entry.role != "split-resource" or entry.cell_line is not None:
                    raise ValueError(
                        f"non-dataset entry {entry.source_id!r} must be role='split-resource' "
                        "with cell_line=None"
                    )
        missing = set(PROFILE_DATASET_IDS) - seen_datasets
        if missing:
            raise ValueError(f"source registry is missing datasets: {sorted(missing)}")
        return self

    def by_dataset(self, dataset_id: str) -> ProfileSourceEntry:
        for entry in self.entries:
            if entry.dataset_id == dataset_id:
                return entry
        raise KeyError(f"unknown profile dataset_id: {dataset_id!r}")

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


class ProfileSourceVerification(BaseModel):
    """Observed byte-level verification evidence for one pinned profile dataset."""

    model_config = StrictModel

    schema_version: Literal[1] = 1
    dataset_id: NonEmpty
    source_id: NonEmpty
    observed_size: int = Field(gt=0)
    observed_sha256: Digest
    observed_inner_h5ad_sha256: Digest | None = None
    # None for raw .h5ad datasets; True/False for archive datasets (e.g. norman.zip).
    extracted_h5ad_verified: bool | None = None

    @model_validator(mode="after")
    def _validate_dataset(self) -> ProfileSourceVerification:
        if self.dataset_id not in PROFILE_DATASET_IDS:
            raise ValueError(f"unsupported profile dataset_id: {self.dataset_id!r}")
        if self.source_id != PROFILE_SOURCE_BY_DATASET[self.dataset_id]:
            raise ValueError("source_id does not match dataset_id")
        if self.observed_inner_h5ad_sha256 is None:
            if self.extracted_h5ad_verified is not None:
                raise ValueError(
                    "extracted_h5ad_verified must be None when observed_inner_h5ad_sha256 is None"
                )
        elif self.extracted_h5ad_verified is None:
            raise ValueError(
                "extracted_h5ad_verified must be explicitly recorded for archive sources"
            )
        return self

    @property
    def dataset_digest(self) -> str:
        return self.observed_inner_h5ad_sha256 or self.observed_sha256


def classify_perturbation(condition: str) -> Literal["control", "single", "double"]:
    """Classify a GEARS or Replogle/Nadig perturbation condition string.

    Note on ``cell-gears==0.1.2`` compatibility:
        Upstream ``cell-gears`` (``gears/utils.py::parse_single_pert`` and
        ``gears/data_utils.py::DataSplitter``) recognizes ``"G+ctrl"`` and
        ``"ctrl+G"`` containing literal ``"ctrl"``, and treats bare gene names
        without ``"ctrl"`` as combinatorial conditions. This helper intentionally
        extends single-gene recognition to bare gene symbols (``"G"``) and
        ``"non-targeting"`` / ``"control"`` tokens so the identical two-stage
        ``simulation_single`` split protocol applies uniformly across Norman
        and the four Replogle/Nadig single-gene Perturb-seq datasets.
    """
    if not isinstance(condition, str) or not condition.strip():
        raise ValueError("condition must be a non-empty string")
    cleaned = condition.strip()
    if cleaned.lower() in CONTROL_TOKENS:
        return "control"
    if "+" in cleaned:
        parts = [part.strip() for part in cleaned.split("+")]
        if len(parts) != 2 or any(not part for part in parts):
            raise ValueError(f"malformed combinatorial condition: {condition!r}")
        non_ctrl = [part for part in parts if part.lower() not in CONTROL_TOKENS]
        if len(non_ctrl) == 0:
            return "control"
        if len(non_ctrl) == 1:
            return "single"
        return "double"
    return "single"


def extract_single_gene(condition: str) -> str:
    """Extract the perturbed gene identifier from a single-gene condition."""
    kind = classify_perturbation(condition)
    if kind != "single":
        raise ValueError(f"expected single-gene perturbation; got {kind} ({condition!r})")
    if "+" in condition:
        a, b = (part.strip() for part in condition.split("+"))
        return b if a.lower() in CONTROL_TOKENS else a
    return condition.strip()


class ProfileSplitMember(BaseModel):
    model_config = StrictModel

    pert: NonEmpty
    split: Literal["train", "val", "test"]
    pert_type: Literal["single", "double"] = "single"


class ProfileSplitManifest(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1] = 1
    unit_id: NonEmpty
    dataset_id: NonEmpty
    cell_line: NonEmpty
    seed: int = Field(ge=0)
    split_protocol: Literal["gears_simulation_single_v1"] = "gears_simulation_single_v1"
    generator_revision: NonEmpty = "cell-gears==0.1.2"
    members: tuple[ProfileSplitMember, ...]
    # Preserves double perturbations (e.g., Norman) for a future combinatorial split.
    combinatorial_perturbations: tuple[NonEmpty, ...] = ()
    # Optional on synthetic manifests; required when emitting passed split receipts.
    source_verification: ProfileSourceVerification | None = None

    @model_validator(mode="after")
    def _validate_members(self) -> ProfileSplitManifest:
        if self.dataset_id not in PROFILE_DATASET_IDS:
            raise ValueError(f"unsupported profile dataset_id: {self.dataset_id!r}")
        if self.unit_id != profile_unit_id(self.dataset_id, self.seed):
            raise ValueError("unit_id does not match dataset_id and seed")
        if self.cell_line != PROFILE_CELL_LINES[self.dataset_id]:
            raise ValueError("cell_line does not match dataset_id")
        if (
            self.source_verification is not None
            and self.source_verification.dataset_id != self.dataset_id
        ):
            raise ValueError("source_verification.dataset_id does not match manifest.dataset_id")
        perts = [m.pert for m in self.members]
        if len(set(perts)) != len(perts):
            raise ValueError("split manifest contains duplicate perturbations")
        if any(m.pert_type != "single" for m in self.members):
            raise ValueError("primary profile split must contain single-gene perturbations only")
        for member in self.members:
            if classify_perturbation(member.pert) != "single":
                raise ValueError(
                    f"split manifest member {member.pert!r} is not a single-gene perturbation"
                )
        splits_present = {m.split for m in self.members}
        if splits_present != {"train", "val", "test"}:
            raise ValueError("split manifest must contain non-empty train, val, and test splits")
        if sum(1 for m in self.members if m.split == "val") < 2:
            raise ValueError("split manifest val partition requires at least 2 perturbations for PDS")
        if sum(1 for m in self.members if m.split == "test") < 2:
            raise ValueError("split manifest test partition requires at least 2 perturbations for PDS")
        genes_by_split: dict[str, set[str]] = {"train": set(), "val": set(), "test": set()}
        for member in self.members:
            genes_by_split[member.split].add(extract_single_gene(member.pert))
        if (
            (genes_by_split["train"] & genes_by_split["val"])
            or (genes_by_split["train"] & genes_by_split["test"])
            or (genes_by_split["val"] & genes_by_split["test"])
        ):
            raise ValueError("split manifest train, val, and test genes must be pairwise disjoint")
        combos = self.combinatorial_perturbations
        if len(set(combos)) != len(combos):
            raise ValueError("combinatorial_perturbations contains duplicates")
        for combo in combos:
            if classify_perturbation(combo) != "double":
                raise ValueError(
                    f"combinatorial_perturbations entry {combo!r} is not a double perturbation"
                )
        if set(perts) & set(combos):
            raise ValueError("combinatorial_perturbations must not overlap primary split members")
        return self

    def perturbations_for(self, split: Literal["train", "val", "test"]) -> tuple[str, ...]:
        return tuple(m.pert for m in self.members if m.split == split)

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


class ProfileSplitGenerationUnit(BaseModel):
    model_config = StrictModel

    unit_id: NonEmpty
    dataset_id: NonEmpty
    seed: int = Field(ge=0)
    input_dataset_digest: Digest
    output_manifest_digest: Digest
    train_count: int = Field(gt=0)
    val_count: int = Field(ge=2)
    test_count: int = Field(ge=2)
    combinatorial_count: int = Field(ge=0)


class ProfileSplitGenerationReceipt(BaseModel):
    """Fixed-seed split generation receipt, modeled on perturbhd_split_generation_receipt."""

    model_config = StrictModel

    schema_version: Literal[1] = 1
    status: Literal["passed"] = "passed"
    split_protocol: Literal["gears_simulation_single_v1"] = "gears_simulation_single_v1"
    generator_revision: NonEmpty = "cell-gears==0.1.2"
    source_registry_digest: Digest
    units: tuple[ProfileSplitGenerationUnit, ...]

    @model_validator(mode="after")
    def _validate_units(self) -> ProfileSplitGenerationReceipt:
        if not self.units:
            raise ValueError("split generation receipt must contain at least one unit")
        unit_ids = [u.unit_id for u in self.units]
        if len(set(unit_ids)) != len(unit_ids):
            raise ValueError("split generation receipt contains duplicate unit_id values")
        dataset_ids = [u.dataset_id for u in self.units]
        if len(set(dataset_ids)) != len(dataset_ids):
            raise ValueError("split generation receipt contains duplicate dataset_id values")
        for unit in self.units:
            if unit.dataset_id not in PROFILE_DATASET_IDS:
                raise ValueError(f"unsupported profile dataset_id: {unit.dataset_id!r}")
            expected_seed = PROFILE_DEFAULT_SEEDS[unit.dataset_id]
            if unit.seed != expected_seed:
                raise ValueError(
                    f"{unit.dataset_id} split receipt requires fixed seed={expected_seed}; "
                    f"got seed={unit.seed}"
                )
            if unit.unit_id != profile_unit_id(unit.dataset_id, unit.seed):
                raise ValueError("split receipt unit_id does not match dataset_id and seed")
        missing = set(PROFILE_DATASET_IDS) - set(dataset_ids)
        if missing:
            raise ValueError(
                f"split generation receipt is missing datasets: {sorted(missing)}"
            )
        return self

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


class ProfileTaskPackage(BaseModel):
    """Public, label-free task contract exposed to Agents for profile prediction.

    Protected ground truth (``true_profiles``, ``de_indices``, private paths)
    deliberately has no field here.
    """

    model_config = StrictModel

    schema_version: Literal[1] = 1
    unit_id: NonEmpty
    dataset_id: NonEmpty
    cell_line: NonEmpty
    split: Literal["val", "test"]
    seed: int = Field(ge=0)
    gene_axis_digest: Digest
    n_genes: int = Field(ge=2)
    evaluation_index: tuple[NonEmpty, ...]
    train_perturbation_ids: tuple[NonEmpty, ...]
    combinatorial_perturbation_ids: tuple[NonEmpty, ...] = ()
    split_manifest_digest: Digest
    source_registry_digest: Digest
    evaluator_contract_digest: Digest
    top_k_de: int = Field(ge=2)
    de_selection_method: DESelectionMethod = "ttest"
    de_exclude_dropouts: bool = False
    des_status: DESStatus = "deferred"

    @model_validator(mode="after")
    def _validate_package(self) -> ProfileTaskPackage:
        if self.dataset_id not in PROFILE_DATASET_IDS:
            raise ValueError(f"unsupported profile dataset_id: {self.dataset_id!r}")
        if self.cell_line != PROFILE_CELL_LINES[self.dataset_id]:
            raise ValueError("cell_line does not match dataset_id")
        if self.top_k_de > self.n_genes:
            raise ValueError("top_k_de cannot exceed n_genes")
        expected_contract = profile_evaluator_contract_digest(
            top_k_de=self.top_k_de,
            de_selection_method=self.de_selection_method,
            des_status=self.des_status,
            de_exclude_dropouts=self.de_exclude_dropouts,
        )
        if self.evaluator_contract_digest != expected_contract:
            raise ValueError(
                "evaluator_contract_digest does not match declared top_k_de, "
                "de_selection_method, de_exclude_dropouts, and des_status"
            )
        if len(self.evaluation_index) < 2:
            raise ValueError("evaluation_index requires at least 2 perturbations for PDS")
        if len(set(self.evaluation_index)) != len(self.evaluation_index):
            raise ValueError("evaluation_index contains duplicates")
        if not self.train_perturbation_ids:
            raise ValueError("train_perturbation_ids must not be empty")
        if len(set(self.train_perturbation_ids)) != len(self.train_perturbation_ids):
            raise ValueError("train_perturbation_ids contains duplicates")
        if set(self.evaluation_index) & set(self.train_perturbation_ids):
            raise ValueError("evaluation_index must not overlap train_perturbation_ids")
        if set(self.evaluation_index) & set(self.combinatorial_perturbation_ids):
            raise ValueError("combinatorial perturbations must not appear in primary evaluation")
        return self

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


class ProfileEvaluatorBinding(BaseModel):
    """Trusted coordinator binding from one frozen ProfileTaskPackage to an OCI image."""

    model_config = StrictModel

    schema_version: Literal[1] = 1
    unit_id: NonEmpty
    task_package_digest: Digest
    evaluator_contract_digest: Digest
    grading_config_digest: Digest
    gene_axis_digest: Digest
    image_reference: NonEmpty

    @model_validator(mode="after")
    def _validate_image(self) -> ProfileEvaluatorBinding:
        if _IMAGE_RE.fullmatch(self.image_reference) is None:
            raise ValueError("image_reference must be pinned by sha256 digest")
        return self

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


def profile_unit_id(dataset_id: str, seed: int) -> str:
    if dataset_id not in PROFILE_DATASET_IDS:
        raise ValueError(f"unsupported profile dataset_id: {dataset_id!r}")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError("seed must be a non-negative integer")
    return f"{dataset_id}-seed{seed}"


def load_profile_source_registry() -> ProfileSourceRegistry:
    """Load the packaged pinned source registry for all 5 profile datasets."""
    resource = importlib.resources.files("alphadiana.data_preprocess.bio.profile").joinpath(
        "source_registry_v1.json"
    )
    return ProfileSourceRegistry.model_validate_json(resource.read_text(encoding="utf-8"))


def load_profile_contract(path: Path, model: type[ContractModel]) -> ContractModel:
    return model.model_validate_json(Path(path).read_text(encoding="utf-8"))


def verify_profile_dataset_source(
    dataset_id: str,
    source_path: Path,
    *,
    extracted_h5ad_path: Path | None = None,
    registry: ProfileSourceRegistry | None = None,
) -> ProfileSourceVerification:
    """Verify local dataset bytes (archive + inner/extracted H5AD) against registry pins.

    Uses ``O_NOFOLLOW`` file descriptors so symbolic links are rejected atomically
    and archive outer + inner SHA-256 hashes are computed on the same open handle
    without path-reopen TOCTOU windows. For archive datasets (``norman_k562``),
    ``extracted_h5ad_verified`` is ``True`` only when ``extracted_h5ad_path`` is
    supplied and matches ``entry.inner_h5ad_sha256``.
    """
    resolved_registry = registry if registry is not None else load_profile_source_registry()
    entry = resolved_registry.by_dataset(dataset_id)

    candidate = Path(source_path)
    observed_inner: str | None = None
    extracted_verified: bool | None = None

    with _open_regular_file_no_follow(candidate, label="source_path") as source_handle:
        observed_size, observed_sha256 = _hash_stream(source_handle)
        if observed_size != entry.expected_size:
            raise ValueError(
                f"{dataset_id} size mismatch: expected {entry.expected_size} bytes, "
                f"got {observed_size}"
            )
        if observed_sha256 != entry.sha256:
            raise ValueError(
                f"{dataset_id} sha256 mismatch: expected {entry.sha256}, got {observed_sha256}"
            )
        if entry.inner_h5ad_sha256 is not None:
            source_handle.seek(0)
            observed_inner = _hash_zip_inner_h5ad(source_handle, label=str(candidate))
            if observed_inner != entry.inner_h5ad_sha256:
                raise ValueError(
                    f"{dataset_id} inner H5AD sha256 mismatch: "
                    f"expected {entry.inner_h5ad_sha256}, got {observed_inner}"
                )

    if entry.inner_h5ad_sha256 is not None:
        if extracted_h5ad_path is not None:
            with _open_regular_file_no_follow(
                Path(extracted_h5ad_path), label="extracted_h5ad_path"
            ) as extracted_handle:
                _, extracted_sha = _hash_stream(extracted_handle)
            if extracted_sha != entry.inner_h5ad_sha256:
                raise ValueError(
                    f"{dataset_id} extracted H5AD sha256 mismatch: "
                    f"expected {entry.inner_h5ad_sha256}, got {extracted_sha}"
                )
            extracted_verified = True
        else:
            extracted_verified = False
    elif extracted_h5ad_path is not None:
        raise ValueError(
            f"extracted_h5ad_path is not valid for non-archive dataset {dataset_id!r}"
        )

    return ProfileSourceVerification(
        dataset_id=dataset_id,
        source_id=entry.source_id,
        observed_size=observed_size,
        observed_sha256=observed_sha256,
        observed_inner_h5ad_sha256=observed_inner,
        extracted_h5ad_verified=extracted_verified,
    )


def _open_regular_file_no_follow(path: Path, *, label: str) -> BinaryIO:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise ValueError(f"{label} must be an existing regular file (not a symlink): {path}") from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"{label} must be an existing regular file (not a symlink): {path}")
        return os.fdopen(fd, "rb")
    except Exception:
        os.close(fd)
        raise


def _hash_stream(handle: BinaryIO) -> tuple[int, str]:
    hasher = hashlib.sha256()
    size = 0
    while chunk := handle.read(_STREAM_CHUNK_BYTES):
        size += len(chunk)
        hasher.update(chunk)
    return size, f"sha256:{hasher.hexdigest()}"


def _hash_zip_inner_h5ad(handle: BinaryIO, *, label: str) -> str:
    try:
        with zipfile.ZipFile(handle, "r") as zf:
            h5ad_members = [
                info
                for info in zf.infolist()
                if not info.is_dir() and info.filename.endswith(".h5ad")
            ]
            if len(h5ad_members) != 1:
                raise ValueError(
                    f"expected exactly 1 .h5ad member inside {label}, found {len(h5ad_members)}"
                )
            hasher = hashlib.sha256()
            with zf.open(h5ad_members[0], "r") as stream:
                while chunk := stream.read(_STREAM_CHUNK_BYTES):
                    hasher.update(chunk)
    except zipfile.BadZipFile as exc:
        raise ValueError(f"archive source is not a valid zip file: {label}") from exc
    return f"sha256:{hasher.hexdigest()}"


__all__ = [
    "CONTROL_TOKENS",
    "PROFILE_CELL_LINES",
    "PROFILE_DATASET_IDS",
    "PROFILE_DEFAULT_SEEDS",
    "PROFILE_EVALUATOR_CONTRACT_DIGEST",
    "PROFILE_SOURCE_BY_DATASET",
    "SCHEMA_VERSION",
    "DESStatus",
    "DESelectionMethod",
    "ProfileEvaluatorBinding",
    "ProfileSourceEntry",
    "ProfileSourcePolicy",
    "ProfileSourceRegistry",
    "ProfileSourceVerification",
    "ProfileSplitGenerationReceipt",
    "ProfileSplitGenerationUnit",
    "ProfileSplitManifest",
    "ProfileSplitMember",
    "ProfileTaskPackage",
    "canonical_digest",
    "classify_perturbation",
    "extract_single_gene",
    "load_profile_contract",
    "load_profile_source_registry",
    "profile_evaluator_contract_digest",
    "profile_unit_id",
    "verify_profile_dataset_source",
]
