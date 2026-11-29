"""Versioned public and trusted contracts for canonical PerturbHD units.

The models stay together because their JSON Schema registry and digest lineage are
one versioned contract. Read in pipeline order: shared primitives, candidate/split
identity, source evidence, task/evaluator bindings, build/freeze evidence,
conformance evidence, then safe readers.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import stat
from pathlib import Path
from typing import Annotated, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

from alphadiana.scorer.bio.models import CandidateKey
from alphadiana.data_preprocess.bio.task_package import TaskPackage

SCHEMA_VERSION = 1
_MAX_CONTRACT_INPUT_BYTES = 64 * 1024 * 1024
CANONICAL_METRIC_IMPLEMENTATION_DIGEST = (
    "sha256:543e0a971bf68627be22013d3e1686e65136133455a88ab277ae5b75dd7332c0"
)
DATASET_IDS = (
    "replogle_k562_essential_full",
    "replogle_rpe1_essential_full",
    "nadig_hepg2_essential_full",
    "nadig_jurkat_essential_full",
)
CELL_LINES = {
    "replogle_k562_essential_full": "K562",
    "replogle_rpe1_essential_full": "RPE1",
    "nadig_hepg2_essential_full": "HepG2",
    "nadig_jurkat_essential_full": "Jurkat",
}
DISPLAY_METHODS = (
    "Mean",
    "GEARS",
    "Linear",
    "PRESAGE",
    "Claude",
    "Replicate",
    "Replicate Direct",
)
OFFICIAL_EVALUATED_STREAMS = (
    "train_mean-tabpfn_100pcs",
    "gears-tabpfn_100pcs",
    "genept_linear-tabpfn_100pcs",
    "presage-tabpfn_100pcs",
    "replicate-tabpfn_100pcs",
    "train_mean-RidgeCV",
    "gears-RidgeCV",
    "genept_linear-RidgeCV",
    "presage-RidgeCV",
    "replicate-RidgeCV",
    "claude_opus_4_6-score-10000",
    "replicate-AUCell",
)
PUBLIC_FIELDS = ("row_id", "pert", "pheno")
PROTECTED_FIELDS = ("mean_effect", "hit", "hit_threshold")
SOURCE_IDS = (
    "perturb-hd-repository",
    "analysis-data",
    "analysis-data-gene",
    "replogle-k562-essential",
    "replogle-rpe1-essential",
    "replogle-k562-gw",
    "nadig-hepg2",
    "nadig-jurkat",
    "msigdb-h-all-2023-1-hs",
    "gears-gene2go",
    "gears-essential-pert-genes",
)
GATE_A_SOURCE_IDS = ("perturb-hd-repository", "analysis-data")
GATE_B_SOURCE_IDS = (
    "perturb-hd-repository",
    "replogle-k562-essential",
    "replogle-rpe1-essential",
    "replogle-k562-gw",
    "nadig-hepg2",
    "nadig-jurkat",
    "msigdb-h-all-2023-1-hs",
)
REPRESENTATIVE_SOURCE_IDS = (
    "perturb-hd-repository",
    "nadig-hepg2",
    "msigdb-h-all-2023-1-hs",
)
SPLIT_GENERATION_SOURCE_IDS = (
    "analysis-data",
    "replogle-k562-essential",
    "replogle-rpe1-essential",
    "nadig-hepg2",
    "nadig-jurkat",
    "gears-gene2go",
    "gears-essential-pert-genes",
)
FREEZE_SOURCE_IDS = tuple(
    dict.fromkeys((*GATE_A_SOURCE_IDS, *GATE_B_SOURCE_IDS, *SPLIT_GENERATION_SOURCE_IDS))
)
_IMAGE_RE = re.compile(r"[^\s@]+@sha256:[0-9a-f]{64}\Z")

StrictModel = ConfigDict(extra="forbid", frozen=True, strict=True, allow_inf_nan=False)
Digest = Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]
NonEmpty = Annotated[str, Field(pattern=r"^\S(?:.*\S)?$")]
Identifier = Annotated[str, Field(pattern=r"^\S+$")]
ContractModel = TypeVar("ContractModel", bound=BaseModel)
_LICENSE_PLACEHOLDERS = frozenset(
    {"", "unknown", "none", "noassertion", "unlicensed", "n/a", "na", "tbd"}
)


# ---- Shared digest and identity primitives ---------------------------------------


def reviewed_license_identifier(value: str | None) -> bool:
    return value is not None and value.strip().casefold() not in _LICENSE_PLACEHOLDERS


def canonical_digest(value: object) -> str:
    payload = json.dumps(
        value,
        allow_nan=False,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


LEGACY_SPLIT_RUNNER_REVISION = "sha256:5866bfa7efa7251ea25210c8a037f9d625a74c4d688e2d59989fd074a6cd276b"
LEGACY_SPLIT_ENVIRONMENT_IDENTITY = {
    "platform": "Linux",
    "machine": "x86_64",
    "python": "3.10.12",
    "packages": (
        ("anndata", "0.11.4", "6ebe71cc3a6eb343f91e80e9e05114b6c86f2e42fef990383eef9004a4b50981"),
        ("cell-gears", "0.1.2", "7cb529328fdc8226301030a2bfecb8ff246fec0842d495d962ce837359f667af"),
        ("dcor", "0.7", "4b9d491f31ae8f72cf8c12cc949a265581b56708b8a23acb6f52718852aa050d"),
        ("h5py", "3.16.0", "47d8f5ccc3b10e8c9590deee559143aea403f6bd859a2e3e4773daa83f26faf1"),
        ("networkx", "3.3", "f518a745b032ee92ccc8af3675fbbdcf4559523fceed5ca5d3755c70d22a47d9"),
        ("numpy", "1.26.4", "1297f1b60849a94a938b07383e16bde9f7f4245c1e0cb28415f0cd5b581defc5"),
        ("pandas", "2.2.2", "d5a9db001347e3cde366e652d299b680551328ece34300e1adb0abb7fc485569"),
        (
            "pyarrow",
            "25.0.1",
            "f5523fef16d009f602d7324f54b67c683446e756b2f3c7fe5b5e6c70551009e8",
        ),
        (
            "pydantic",
            "2.13.5",
            "4a9e961aefe675588976a4441c09f6576ae323f396d570f773e8fddbac8ac072",
        ),
        (
            "pydantic-core",
            "2.46.5",
            "ba17ef66de59e8163d7f88ceaa1126a51e0713687c75cf405a67227f91b7946c",
        ),
        ("scanpy", "1.10.2", "4fd9032b3d7e8ef9631e9ce31f6c96751fc7279540563b68915e1cfbfdbddc80"),
        (
            "scikit-learn",
            "1.5.1",
            "0cd28dede34b7f17262f7f451af814db8fe5896138522594a1ccdd077b51579b",
        ),
        ("scipy", "1.14.1", "ac09c776c340e14b2a3550dc9ad97c7f8c96461684f98f6b30e286cb96f7cc68"),
        ("torch", "2.13.0", "605b5039eba92e3d763a2c849e912df2e6c9b7393cac20c4f418de0c230ca237"),
        (
            "torch-geometric",
            "2.8.0.post1",
            "9dcef375650eea6e3dbf781e1845cad99b726ccf8c1e7a69f7a444a1f4401265",
        ),
        ("tqdm", "4.66.5", "ef1841b6fe829bf3ebdf9c10379eea868d87e67d7713c99f47ece452faaae601"),
    ),
}
LEGACY_SPLIT_ENVIRONMENT_DIGEST = canonical_digest(LEGACY_SPLIT_ENVIRONMENT_IDENTITY)

# v2 records the qualified runtime and package versions. Distribution metadata
# and entire installed trees are not execution inputs or stability guards.
_HISTORICAL_V2_SPLIT_RUNNER_REVISIONS = (
    "sha256:ca118c1cbf5b26af44eafbb01fa42a0ae0755c85f135cbb04370820f5f53c224",
    "sha256:4bcfaee1a536ddd39b0baaa690480b6f3050a4daeeb0a15f8a530bf23bdebf2b",
    "sha256:e8712ae74c6bf0a33e0efda3859802b4a1dc928be2a1eb82aa1fc471a13582b3",
)
SPLIT_RUNNER_REVISION = "sha256:6bfeeb954852650a3dd0d112e3681ebcd19ad6ec89dbacf14fce06edf551441d"
SPLIT_ENVIRONMENT_IDENTITY = {
    **{
        key: LEGACY_SPLIT_ENVIRONMENT_IDENTITY[key]
        for key in ("platform", "machine", "python")
    },
    "profile": "perturbhd-split-runtime-v2",
    "packages": tuple(
        (name, version)
        for name, version, _digest in LEGACY_SPLIT_ENVIRONMENT_IDENTITY["packages"]
    ),
}
SPLIT_ENVIRONMENT_DIGEST = canonical_digest(SPLIT_ENVIRONMENT_IDENTITY)



def file_digest(path: Path) -> str:
    try:
        before = os.lstat(path)
    except OSError as exc:
        raise FileNotFoundError(f"digest input is missing: {path.name}") from exc
    if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode):
        raise FileNotFoundError(f"digest input is not a regular file: {path.name}")
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as exc:
        raise FileNotFoundError(f"digest input is missing or unsafe: {path.name}") from exc
    try:
        opened = os.fstat(descriptor)
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise RuntimeError(f"digest input changed while opening: {path.name}")
        digest = hashlib.sha256()
        while chunk := os.read(descriptor, 1024 * 1024):
            digest.update(chunk)
        after = os.fstat(descriptor)
        if (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) != (
            opened.st_dev,
            opened.st_ino,
            opened.st_size,
            opened.st_mtime_ns,
        ):
            raise RuntimeError(f"digest input changed while reading: {path.name}")
        return f"sha256:{digest.hexdigest()}"
    finally:
        os.close(descriptor)


def unit_id(dataset_id: str, seed: int) -> str:
    return f"{dataset_id}-seed{seed}"


# ---- Candidate and split identity ------------------------------------------------


class CandidateIndexRow(BaseModel):
    model_config = StrictModel

    position: int = Field(ge=0)
    pert: Identifier
    pheno: Identifier

    @property
    def key(self) -> CandidateKey:
        return CandidateKey(self.pert, self.pheno)


class PerturbHDCandidateIndex(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1] = SCHEMA_VERSION
    unit_id: NonEmpty
    rows: tuple[CandidateIndexRow, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def rows_are_ordered_and_unique(self) -> PerturbHDCandidateIndex:
        if tuple(row.position for row in self.rows) != tuple(range(len(self.rows))):
            raise ValueError("candidate positions must be contiguous and start at zero")
        keys = tuple(row.key for row in self.rows)
        if len(keys) != len(set(keys)):
            raise ValueError("candidate index contains duplicate (pert, pheno) rows")
        return self

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


class SplitMember(BaseModel):
    model_config = StrictModel

    perturbation: Identifier
    split: Literal["train", "val", "test"]


class PerturbHDSplitManifest(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1] = SCHEMA_VERSION
    unit_id: NonEmpty
    dataset_id: Literal[
        "replogle_k562_essential_full",
        "replogle_rpe1_essential_full",
        "nadig_hepg2_essential_full",
        "nadig_jurkat_essential_full",
    ]
    seed: int = Field(ge=1, le=3)
    split_type: Literal["simulation"] = "simulation"
    train_fraction: Literal[0.75] = 0.75
    evidence_source: Literal["official", "artifact-derived", "imported"]
    generator_revision: NonEmpty
    environment_digest: Digest
    members: tuple[SplitMember, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def identity_and_members_agree(self) -> PerturbHDSplitManifest:
        if self.unit_id != unit_id(self.dataset_id, self.seed):
            raise ValueError("split unit_id does not match dataset_id and seed")
        perturbations = tuple(member.perturbation for member in self.members)
        if len(perturbations) != len(set(perturbations)):
            raise ValueError("split manifest contains duplicate perturbations")
        observed = {member.split for member in self.members}
        if observed != {"train", "val", "test"}:
            raise ValueError("split manifest must contain train, val, and test members")
        if tuple(self.members) != tuple(
            sorted(self.members, key=lambda item: (item.perturbation, item.split))
        ):
            raise ValueError("split members must be sorted by perturbation")
        return self

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))

    @property
    def test_perturbations(self) -> tuple[str, ...]:
        return tuple(member.perturbation for member in self.members if member.split == "test")


# ---- Source identity, verification, and split evidence ---------------------------


class SourcePolicy(BaseModel):
    model_config = StrictModel

    ci_download: bool
    cache: bool
    redistribute: bool
    user_supplied: bool


class PerturbHDSourceEntry(BaseModel):
    model_config = StrictModel

    source_id: Identifier
    role: Literal["code", "official-analysis", "raw-data", "pathway-data", "split-resource"]
    uri: Annotated[str, Field(pattern=r"^https://")]
    checkout_path: NonEmpty | None = None
    filename: NonEmpty | None = None
    expected_size: int | None = Field(default=None, gt=0)
    sha256: Digest | None = None
    revision: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")] | None = None
    identity_status: Literal["verified", "unverified"]
    license_id: NonEmpty | None = None
    license_status: Literal["known", "unknown", "incompatible"]
    policy: SourcePolicy

    @model_validator(mode="after")
    def identity_and_policy_are_honest(self) -> PerturbHDSourceEntry:
        if Path(self.source_id).name != self.source_id or self.source_id in {".", ".."}:
            raise ValueError("source_id must be a safe path segment")
        if self.filename is not None and (
            Path(self.filename).name != self.filename or self.filename in {".", ".."}
        ):
            raise ValueError("source filename must be a safe path segment")
        if self.identity_status == "verified" and self.sha256 is None and self.revision is None:
            raise ValueError("verified sources require a content digest or revision")
        if self.role == "code" and self.checkout_path is None:
            raise ValueError("code sources require a checkout path")
        if self.role != "code" and self.checkout_path is not None:
            raise ValueError("file sources cannot declare a checkout path")
        if self.role != "code" and self.filename is None:
            raise ValueError("file sources require a filename")
        if self.sha256 is not None and self.expected_size is None:
            raise ValueError("content-addressed sources require expected_size")
        if self.license_status == "known" and not reviewed_license_identifier(self.license_id):
            raise ValueError("known source licenses require a license identifier")
        if self.license_status != "known" and self.policy.redistribute:
            raise ValueError("unknown or incompatible licenses cannot allow redistribution")
        return self


class PerturbHDSourceRegistry(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1] = SCHEMA_VERSION
    upstream_revision: Literal["36620ca45f18fb088dd894cea5336744524dff0a"]
    entries: tuple[PerturbHDSourceEntry, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def source_ids_are_unique(self) -> PerturbHDSourceRegistry:
        source_ids = tuple(entry.source_id for entry in self.entries)
        if len(source_ids) != len(set(source_ids)):
            raise ValueError("source registry contains duplicate source IDs")
        if set(source_ids) != set(SOURCE_IDS):
            raise ValueError("source registry does not contain the canonical source set")
        return self

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


class SourceVerificationEntry(BaseModel):
    model_config = StrictModel

    source_id: Identifier
    status: Literal["verified", "missing", "unverified", "mismatch", "incompatible"]
    observed_size: int | None = Field(default=None, ge=0)
    observed_sha256: Digest | None = None
    observed_revision: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")] | None = None
    license_id: NonEmpty | None = None
    reason_code: NonEmpty | None = None

    @model_validator(mode="after")
    def observations_are_coherent(self) -> SourceVerificationEntry:
        if self.observed_sha256 is not None and self.observed_size is None:
            raise ValueError("an observed source digest requires an observed size")
        if self.observed_sha256 is not None and self.observed_revision is not None:
            raise ValueError("source evidence cannot identify both file bytes and a revision")
        if self.status == "verified" and (
            self.license_id is None
            or (self.observed_sha256 is None and self.observed_revision is None)
        ):
            raise ValueError("verified source evidence requires identity and license observations")
        return self


class PerturbHDSourceVerificationReport(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1] = SCHEMA_VERSION
    scope: Literal["gate-a", "gate-b", "representative", "split-generation", "all"]
    status: Literal["passed", "failed", "inconclusive"]
    source_registry_digest: Digest
    entries: tuple[SourceVerificationEntry, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def status_matches_entries(self) -> PerturbHDSourceVerificationReport:
        source_ids = tuple(entry.source_id for entry in self.entries)
        if len(source_ids) != len(set(source_ids)):
            raise ValueError("source verification contains duplicate source IDs")
        expected_sources = {
            "gate-a": set(GATE_A_SOURCE_IDS),
            "gate-b": set(GATE_B_SOURCE_IDS),
            "representative": set(REPRESENTATIVE_SOURCE_IDS),
            "split-generation": set(SPLIT_GENERATION_SOURCE_IDS),
            "all": set(SOURCE_IDS),
        }[self.scope]
        if set(source_ids) != expected_sources:
            raise ValueError("source verification entries do not match its scope")
        states = {entry.status for entry in self.entries}
        expected = "passed"
        if states & {"mismatch", "incompatible"}:
            expected = "failed"
        elif states & {"missing", "unverified"}:
            expected = "inconclusive"
        if self.status != expected:
            raise ValueError("source verification status does not match entries")
        return self

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


class SplitManifestEvidence(BaseModel):
    model_config = StrictModel

    unit_id: NonEmpty
    manifest_digest: Digest
    member_count: int = Field(gt=0)
    train_count: int = Field(gt=0)
    val_count: int = Field(gt=0)
    test_count: int = Field(gt=0)
    evidence_source: Literal["official", "artifact-derived", "imported"]
    reference_manifest_digest: Digest | None = None
    membership_match: bool | None = None

    @model_validator(mode="after")
    def counts_agree(self) -> SplitManifestEvidence:
        if self.member_count != self.train_count + self.val_count + self.test_count:
            raise ValueError("split evidence counts do not add up")
        if self.evidence_source == "official":
            if self.reference_manifest_digest is None or self.membership_match is not True:
                raise ValueError("official split evidence requires matching reference membership")
        elif self.reference_manifest_digest is not None or self.membership_match is not None:
            raise ValueError("non-official split evidence cannot claim official parity")
        return self


class PerturbHDSplitGenerationUnit(BaseModel):
    model_config = StrictModel

    unit_id: NonEmpty
    input_dataset_digest: Digest
    output_manifest_digest: Digest


class PerturbHDSplitGenerationReceipt(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1, 2] = 2
    status: Literal["passed"]
    generator_revision: Literal["cell-gears==0.1.2"]
    runner_revision: Digest
    environment_digest: Digest
    source_verification_report_digest: Digest
    reference_split_build_digest: Digest
    units: tuple[PerturbHDSplitGenerationUnit, ...]

    @model_validator(mode="after")
    def units_are_complete_and_unique(self) -> PerturbHDSplitGenerationReceipt:
        expected = {
            unit_id(dataset, seed) for dataset in DATASET_IDS for seed in range(1, 4)
        }
        observed = tuple(unit.unit_id for unit in self.units)
        if len(observed) != len(set(observed)):
            raise ValueError("split generation receipt contains duplicate units")
        if set(observed) != expected or len(observed) != 12:
            raise ValueError(
                "split generation receipt must contain exactly twelve units"
            )
        runner_revisions, environment_digest = (
            ((LEGACY_SPLIT_RUNNER_REVISION,), LEGACY_SPLIT_ENVIRONMENT_DIGEST)
            if self.schema_version == 1
            else (
                (SPLIT_RUNNER_REVISION, *_HISTORICAL_V2_SPLIT_RUNNER_REVISIONS),
                SPLIT_ENVIRONMENT_DIGEST,
            )
        )
        if self.runner_revision not in runner_revisions:
            raise ValueError(
                "split generation receipt does not use the owned runner revision"
            )
        if self.environment_digest != environment_digest:
            raise ValueError(
                "split generation receipt does not use the reviewed environment"
            )
        return self

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


class PerturbHDSplitBuildReport(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1] = SCHEMA_VERSION
    status: Literal["passed", "failed", "inconclusive"]
    source_registry_digest: Digest
    analysis_archive_digest: Digest | None = None
    source_verification_report_digest: Digest | None = None
    reference_split_build_digest: Digest | None = None
    split_generation_receipt_digest: Digest | None = None
    manifests: tuple[SplitManifestEvidence, ...]
    errors: tuple[NonEmpty, ...] = ()
    missing_evidence: tuple[NonEmpty, ...] = ()

    @model_validator(mode="after")
    def status_matches_manifests(self) -> PerturbHDSplitBuildReport:
        expected_units = {unit_id(dataset, seed) for dataset in DATASET_IDS for seed in range(1, 4)}
        observed = tuple(item.unit_id for item in self.manifests)
        if len(observed) != len(set(observed)):
            raise ValueError("split build report contains duplicate units")
        complete = set(observed) == expected_units and len(observed) == 12
        sources = {item.evidence_source for item in self.manifests}
        if complete and sources == {"official"} and self.source_verification_report_digest is None:
            raise ValueError("official split manifests require source verification evidence")
        if complete and sources == {"official"} and self.reference_split_build_digest is None:
            raise ValueError("official split manifests require reference split-build evidence")
        if complete and sources == {"official"} and self.split_generation_receipt_digest is None:
            raise ValueError("official split manifests require an owned generation receipt")
        if sources != {"official"} and self.split_generation_receipt_digest is not None:
            raise ValueError(
                "non-official split manifests cannot claim an owned generation receipt"
            )
        if complete and sources == {"artifact-derived"} and self.analysis_archive_digest is None:
            raise ValueError("artifact-derived split manifests require an analysis archive digest")
        if self.errors:
            expected_status = "failed"
        elif complete and sources == {"official"} and not self.missing_evidence:
            expected_status = "passed"
        else:
            expected_status = "inconclusive"
        if self.status != expected_status:
            raise ValueError("split build status does not match manifests and errors")
        return self

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


# ---- Public task and protected evaluator bindings --------------------------------


class PerturbHDTaskContract(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1] = SCHEMA_VERSION
    unit_id: NonEmpty
    dataset_id: Literal[
        "replogle_k562_essential_full",
        "replogle_rpe1_essential_full",
        "nadig_hepg2_essential_full",
        "nadig_jurkat_essential_full",
    ]
    cell_line: Literal["K562", "RPE1", "HepG2", "Jurkat"]
    split_seed: int = Field(ge=1, le=3)
    replicate_mode: Literal["biological", "technical"]
    upstream_revision: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
    source_registry_digest: Digest
    phenotype_collection: Literal["MSigDB-2023.1.Hs-h.all"]
    split_manifest_digest: Digest
    candidate_index_digest: Digest
    candidate_index_rows: int = Field(gt=0)
    candidate_order: Literal["position"] = "position"
    perturbation_id_normalization: Literal["gene-symbol-exact"] = "gene-symbol-exact"
    evaluator_contract_digest: Digest
    budget_fraction: Literal[0.05] = 0.05
    fdr_target: Literal[0.2] = 0.2
    task_package_digest: Digest
    public_field_allowlist: tuple[NonEmpty, ...]
    protected_field_list: tuple[NonEmpty, ...]
    test_perturbation_ids: tuple[Identifier, ...] = Field(min_length=1)
    phenotype_ids: tuple[Identifier, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def frozen_semantics_are_consistent(self) -> PerturbHDTaskContract:
        if self.unit_id != unit_id(self.dataset_id, self.split_seed):
            raise ValueError("task unit_id does not match dataset_id and split_seed")
        if self.cell_line != CELL_LINES[self.dataset_id]:
            raise ValueError("task cell_line does not match dataset_id")
        expected_mode = "biological" if self.cell_line == "K562" else "technical"
        if self.replicate_mode != expected_mode:
            raise ValueError("task replicate_mode does not match the cell line")
        if self.public_field_allowlist != PUBLIC_FIELDS:
            raise ValueError("task public_field_allowlist does not match the frozen fields")
        if self.protected_field_list != PROTECTED_FIELDS:
            raise ValueError("task protected_field_list does not match the frozen fields")
        if len(self.test_perturbation_ids) != len(set(self.test_perturbation_ids)):
            raise ValueError("task test_perturbation_ids contain duplicates")
        if tuple(sorted(self.test_perturbation_ids)) != self.test_perturbation_ids:
            raise ValueError("task test_perturbation_ids must be sorted")
        if len(self.phenotype_ids) != len(set(self.phenotype_ids)):
            raise ValueError("task phenotype_ids contain duplicates")
        if tuple(sorted(self.phenotype_ids)) != self.phenotype_ids:
            raise ValueError("task phenotype_ids must be sorted")
        return self

    def to_task_package(self, candidate_index: PerturbHDCandidateIndex) -> TaskPackage:
        if candidate_index.unit_id != self.unit_id:
            raise ValueError("candidate index unit does not match task contract")
        if candidate_index.digest != self.candidate_index_digest:
            raise ValueError("candidate index digest does not match task contract")
        if len(candidate_index.rows) != self.candidate_index_rows:
            raise ValueError("candidate index row count does not match task contract")
        expected_index = tuple(
            (perturbation, phenotype)
            for perturbation in self.test_perturbation_ids
            for phenotype in self.phenotype_ids
        )
        actual_index = tuple((row.pert, row.pheno) for row in candidate_index.rows)
        if actual_index != expected_index:
            raise ValueError("candidate index does not match the complete frozen task index")
        package = TaskPackage(
            task_id=self.unit_id,
            upstream_revision=self.upstream_revision,
            split=f"simulation-seed-{self.split_seed}",
            evaluation_index=tuple(row.key for row in candidate_index.rows),
            evaluator_contract_digest=self.evaluator_contract_digest,
            datasets=(self.dataset_id,),
            budget_fraction=self.budget_fraction,
            fdr_target=self.fdr_target,
        )
        if package.digest != self.task_package_digest:
            raise ValueError("TaskPackage digest does not match task contract")
        return package

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


class PerturbHDPinnedFile(BaseModel):
    model_config = StrictModel

    path: Path = Field(repr=False)
    size_bytes: int = Field(gt=0)
    sha256: Digest

    @model_validator(mode="after")
    def path_is_portable(self) -> PerturbHDPinnedFile:
        if (
            self.path.is_absolute()
            or self.path == Path(".")
            or ".." in self.path.parts
            or "\\" in str(self.path)
        ):
            raise ValueError("pinned file path must be a safe relative path")
        return self


class PerturbHDTaskBinding(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1] = SCHEMA_VERSION
    unit_id: NonEmpty
    task_contract: PerturbHDPinnedFile
    candidate_index: PerturbHDPinnedFile
    split_manifest: PerturbHDPinnedFile
    public_tasks: PerturbHDPinnedFile


class PerturbHDEvaluatorBinding(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1] = SCHEMA_VERSION
    evaluator_contract_digest: Digest
    grading_config_digest: Digest
    image_reference: NonEmpty

    @model_validator(mode="after")
    def image_is_digest_pinned(self) -> PerturbHDEvaluatorBinding:
        if _IMAGE_RE.fullmatch(self.image_reference) is None:
            raise ValueError("evaluator image must be an OCI sha256 digest reference")
        return self

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


class PerturbHDEvaluatorBuildManifest(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1] = SCHEMA_VERSION
    unit_id: NonEmpty
    task_contract_digest: Digest
    candidate_index_digest: Digest
    split_manifest_digest: Digest
    source_registry_digest: Digest
    evaluator_contract_digest: Digest
    effects_digest: Digest
    labels_digest: Digest
    row_count: int = Field(gt=0)

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


# ---- Reconstruction, image, scale, and freeze evidence ---------------------------


class PerturbHDReconstructionEnvironment(BaseModel):
    model_config = StrictModel

    python: NonEmpty
    numpy: NonEmpty
    pandas: NonEmpty
    anndata: NonEmpty
    scanpy: NonEmpty
    scikit_learn: NonEmpty
    pyscenic: NonEmpty
    ctxcore: NonEmpty
    worker_count: Literal[1] = 1
    aucell_seed: Literal[0] = 0
    dtype: NonEmpty


class PerturbHDResourceUsage(BaseModel):
    model_config = StrictModel

    elapsed_seconds: float = Field(ge=0)
    peak_rss_bytes: int = Field(ge=0)
    output_bytes: int = Field(ge=0)
    cpu_count: int = Field(gt=0)
    gpu_used: Literal[False] = False


class PerturbHDReconstructionComparison(BaseModel):
    model_config = StrictModel

    split_members: int = Field(gt=0)
    pathway_count: int = Field(gt=0)
    expected_pathway_rows: int = Field(gt=0)
    observed_pathway_rows: int = Field(gt=0)
    expected_pathway_keys_digest: Digest
    observed_pathway_keys_digest: Digest
    expected_split_membership_digest: Digest
    observed_split_membership_digest: Digest
    expected_candidate_index_digest: Digest
    observed_candidate_index_digest: Digest
    expected_hit_assignments_digest: Digest
    observed_hit_assignments_digest: Digest
    formal_candidate_rows: int = Field(gt=0)
    official_replay_rows: int = Field(gt=0)
    expected_hit_count: int = Field(ge=0)
    observed_hit_count: int = Field(ge=0)
    max_abs_effect_error: float | None = Field(default=None, ge=0)
    effect_tolerance: float = Field(gt=0)
    split_membership_match: bool
    pathway_rows_match: bool
    effects_match: bool
    hit_counts_match: bool
    hit_assignments_match: bool
    candidate_index_match: bool

    @model_validator(mode="after")
    def derived_matches_are_consistent(self) -> PerturbHDReconstructionComparison:
        if self.split_membership_match != (
            self.expected_split_membership_digest == self.observed_split_membership_digest
        ):
            raise ValueError("split membership match does not agree with its digests")
        expected_pathway_match = (
            self.expected_pathway_rows == self.observed_pathway_rows
            and self.expected_pathway_keys_digest == self.observed_pathway_keys_digest
        )
        if self.pathway_rows_match != expected_pathway_match:
            raise ValueError("pathway row match does not agree with row identities")
        if self.effects_match != (
            self.max_abs_effect_error is not None
            and self.max_abs_effect_error <= self.effect_tolerance
        ):
            raise ValueError("effect match does not agree with its tolerance")
        if self.hit_counts_match != (self.expected_hit_count == self.observed_hit_count):
            raise ValueError("hit-count match does not agree with hit counts")
        if self.hit_assignments_match != (
            self.expected_hit_assignments_digest == self.observed_hit_assignments_digest
        ):
            raise ValueError("hit-assignment match does not agree with its digests")
        if self.candidate_index_match != (
            self.expected_candidate_index_digest == self.observed_candidate_index_digest
        ):
            raise ValueError("candidate-index match does not agree with its digests")
        if self.passed and (
            self.expected_pathway_rows != self.formal_candidate_rows
            or self.observed_pathway_rows != self.formal_candidate_rows
        ):
            raise ValueError("passing reconstruction must compare the complete formal index")
        return self

    @property
    def passed(self) -> bool:
        return all(
            (
                self.split_membership_match,
                self.pathway_rows_match,
                self.effects_match,
                self.hit_counts_match,
                self.hit_assignments_match,
                self.candidate_index_match,
            )
        )


class PerturbHDReconstructionReport(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1] = SCHEMA_VERSION
    status: Literal["passed", "failed", "inconclusive"]
    classification: Literal[
        "none",
        "reconstruction-error",
        "insufficient-evidence",
    ]
    unit_id: NonEmpty
    source_registry_digest: Digest
    source_verification_report_digest: Digest
    split_build_report_digest: Digest | None = None
    conformance_report_digest: Digest | None = None
    environment: PerturbHDReconstructionEnvironment | None = None
    resources: PerturbHDResourceUsage
    comparison: PerturbHDReconstructionComparison | None = None
    task_contract_digest: Digest | None = None
    candidate_index_digest: Digest | None = None
    evaluator_build_manifest_digest: Digest | None = None
    missing_evidence: tuple[NonEmpty, ...] = ()
    errors: tuple[NonEmpty, ...] = ()

    @model_validator(mode="after")
    def disposition_matches_evidence(self) -> PerturbHDReconstructionReport:
        expected_units = {
            unit_id(dataset_id, seed) for dataset_id in DATASET_IDS for seed in (1, 2, 3)
        }
        if self.unit_id not in expected_units:
            raise ValueError("reconstruction report unit is not canonical")
        outputs = (
            self.task_contract_digest,
            self.candidate_index_digest,
            self.evaluator_build_manifest_digest,
        )
        passed = (
            self.comparison is not None
            and self.comparison.passed
            and self.comparison.observed_candidate_index_digest == self.candidate_index_digest
            and all(value is not None for value in outputs)
            and self.environment is not None
            and self.conformance_report_digest is not None
            and self.split_build_report_digest is not None
            and not self.missing_evidence
            and not self.errors
        )
        if self.status == "passed":
            if not passed or self.classification != "none":
                raise ValueError("passed reconstruction requires complete matching evidence")
        elif self.status == "failed":
            if (
                not self.errors
                or self.classification != "reconstruction-error"
                or any(value is not None for value in outputs)
            ):
                raise ValueError("failed reconstruction requires a classified implementation error")
        elif (
            not self.missing_evidence
            or self.errors
            or self.classification != "insufficient-evidence"
            or any(value is not None for value in outputs)
        ):
            raise ValueError("inconclusive reconstruction requires only named missing evidence")
        return self

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


class PerturbHDEvaluatorImageReport(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1] = SCHEMA_VERSION
    status: Literal["passed", "failed", "inconclusive"]
    unit_id: NonEmpty
    evaluator_binding_digest: Digest | None = None
    expected_image_digest: Digest | None = None
    observed_image_digest: Digest | None = None
    evaluator_contract_digest: Digest
    evaluator_build_manifest_digest: Digest
    grader_bundle_digest: Digest
    base_image_reference: NonEmpty
    base_image_digest: Digest
    base_image_license_id: NonEmpty
    base_image_verified: bool
    labels_verified: bool
    smoke_test_passed: bool
    reason_code: NonEmpty | None = None

    @model_validator(mode="after")
    def image_status_matches_evidence(self) -> PerturbHDEvaluatorImageReport:
        if not reviewed_license_identifier(self.base_image_license_id):
            raise ValueError("base evaluator image requires a reviewed license identifier")
        if _IMAGE_RE.fullmatch(self.base_image_reference) is None:
            raise ValueError("base evaluator image must be an OCI sha256 digest reference")
        if self.base_image_reference.rsplit("@", 1)[1] != self.base_image_digest:
            raise ValueError("base evaluator image digest does not match its reference")
        passed = (
            self.evaluator_binding_digest is not None
            and self.expected_image_digest is not None
            and self.observed_image_digest == self.expected_image_digest
            and self.base_image_verified
            and self.labels_verified
            and self.smoke_test_passed
            and self.reason_code is None
        )
        if (self.status == "passed") != passed:
            raise ValueError("evaluator image status does not match verification evidence")
        if self.status != "passed" and self.reason_code is None:
            raise ValueError("non-passing image verification requires a reason code")
        return self

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


class PerturbHDScaleUnit(BaseModel):
    model_config = StrictModel

    unit_id: NonEmpty
    reconstruction_report_digest: Digest
    task_contract_digest: Digest
    candidate_index_digest: Digest
    evaluator_build_manifest_digest: Digest


class PerturbHDScaleReport(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1] = SCHEMA_VERSION
    status: Literal["passed", "failed", "inconclusive"]
    source_registry_digest: Digest
    source_verification_report_digest: Digest
    split_build_report_digest: Digest | None = None
    conformance_report_digest: Digest | None = None
    units: tuple[PerturbHDScaleUnit, ...] = ()
    missing_evidence: tuple[NonEmpty, ...] = ()
    errors: tuple[NonEmpty, ...] = ()

    @model_validator(mode="after")
    def status_matches_units(self) -> PerturbHDScaleReport:
        expected = tuple(
            unit_id(dataset_id, seed) for dataset_id in DATASET_IDS for seed in (1, 2, 3)
        )
        complete = tuple(unit.unit_id for unit in self.units) == expected
        if self.status == "passed":
            if (
                not complete
                or self.split_build_report_digest is None
                or self.conformance_report_digest is None
                or self.missing_evidence
                or self.errors
            ):
                raise ValueError("passed scale report requires twelve complete units")
        elif self.status == "failed":
            if not self.errors or self.units:
                raise ValueError("failed scale report requires errors and no published units")
        elif not self.missing_evidence or self.errors or self.units:
            raise ValueError("inconclusive scale report requires missing evidence and no units")
        return self

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


class PerturbHDFreezeUnit(BaseModel):
    model_config = StrictModel

    unit_id: NonEmpty
    phenotype_ids: tuple[Identifier, ...] = Field(min_length=50, max_length=50)
    candidate_index_rows: int = Field(gt=0)
    task_contract_digest: Digest
    candidate_index_digest: Digest
    split_manifest_digest: Digest
    public_tasks_digest: Digest
    evaluator_build_manifest_digest: Digest
    evaluator_binding_digest: Digest
    evaluator_image_report_digest: Digest

    @model_validator(mode="after")
    def phenotypes_are_canonical(self) -> PerturbHDFreezeUnit:
        if (
            len(set(self.phenotype_ids)) != 50
            or tuple(sorted(self.phenotype_ids)) != self.phenotype_ids
        ):
            raise ValueError("freeze unit requires 50 sorted unique phenotype IDs")
        return self


class PerturbHDFreezeDecision(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1] = SCHEMA_VERSION
    status: Literal["Ready", "Not ready", "Inconclusive"]
    source_registry_digest: Digest
    conformance_report_digest: Digest | None = None
    split_build_report_digest: Digest | None = None
    reconstruction_report_digest: Digest | None = None
    scale_report_digest: Digest | None = None
    accepted_unit_count: int = Field(ge=0, le=12)
    freeze_manifest_digest: Digest | None = None
    reason_codes: tuple[Identifier, ...] = ()
    next_owner: NonEmpty | None = None

    @model_validator(mode="after")
    def decision_matches_evidence(self) -> PerturbHDFreezeDecision:
        evidence = (
            self.conformance_report_digest,
            self.split_build_report_digest,
            self.reconstruction_report_digest,
            self.scale_report_digest,
        )
        if self.status == "Ready":
            if (
                any(value is None for value in evidence)
                or self.accepted_unit_count != 12
                or self.freeze_manifest_digest is None
                or self.reason_codes
                or self.next_owner is not None
            ):
                raise ValueError("Ready decision requires complete twelve-unit evidence")
        elif (
            self.freeze_manifest_digest is not None
            or not self.reason_codes
            or self.next_owner is None
        ):
            raise ValueError("non-Ready decision requires reasons and no freeze manifest")
        return self

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


class PerturbHDFreezeManifest(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1] = SCHEMA_VERSION
    upstream_revision: Literal["36620ca45f18fb088dd894cea5336744524dff0a"]
    source_registry_digest: Digest
    sources: tuple[PerturbHDSourceEntry, ...]
    conformance_report_digest: Digest
    split_build_report_digest: Digest
    reconstruction_report_digest: Digest
    scale_report_digest: Digest
    evaluator_contract_digest: Digest
    phenotype_collection: Literal["MSigDB-2023.1.Hs-h.all"]
    phenotype_ids: tuple[Identifier, ...] = Field(min_length=50, max_length=50)
    display_methods: tuple[NonEmpty, ...]
    official_evaluated_streams: tuple[NonEmpty, ...]
    units: tuple[PerturbHDFreezeUnit, ...] = Field(min_length=12, max_length=12)

    @model_validator(mode="after")
    def frozen_inputs_are_complete(self) -> PerturbHDFreezeManifest:
        registry = PerturbHDSourceRegistry(
            upstream_revision=self.upstream_revision,
            entries=self.sources,
        )
        if registry.digest != self.source_registry_digest:
            raise ValueError("freeze sources do not match the source registry digest")
        affecting = tuple(
            source
            for source_id in FREEZE_SOURCE_IDS
            for source in self.sources
            if source.source_id == source_id
        )
        if any(
            source.identity_status != "verified" or source.license_status != "known"
            for source in affecting
        ):
            raise ValueError("Ready freeze sources require reviewed identities and licenses")
        if self.display_methods != DISPLAY_METHODS:
            raise ValueError("freeze display methods do not match conformance provenance")
        if self.official_evaluated_streams != OFFICIAL_EVALUATED_STREAMS:
            raise ValueError("freeze stream set does not match conformance provenance")
        if any(unit.phenotype_ids != self.phenotype_ids for unit in self.units):
            raise ValueError("freeze units do not share one frozen phenotype set")
        expected_units = tuple(
            unit_id(dataset_id, seed) for dataset_id in DATASET_IDS for seed in (1, 2, 3)
        )
        if tuple(unit.unit_id for unit in self.units) != expected_units:
            raise ValueError("freeze manifest requires the canonical twelve-unit order")
        return self

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


# ---- Official-archive conformance evidence ---------------------------------------


class PerturbHDConformanceCell(BaseModel):
    model_config = StrictModel

    metric: Literal["recall_at_budget", "recall_at_fdr"]
    dataset_id: Literal[
        "replogle_k562_essential_full",
        "replogle_rpe1_essential_full",
        "nadig_hepg2_essential_full",
        "nadig_jurkat_essential_full",
    ]
    method: Literal[
        "Mean",
        "GEARS",
        "Linear",
        "PRESAGE",
        "Claude",
        "Replicate",
        "Replicate Direct",
    ]
    actual: float = Field(ge=0, le=1)
    official: float = Field(ge=0, le=1)
    absolute_error: float = Field(ge=0)
    tolerance: float = Field(gt=0)
    tie_path: bool
    monte_carlo_standard_error: float | None = Field(default=None, ge=0)
    displayed_match: bool
    passed: bool

    @model_validator(mode="after")
    def evidence_is_derived_from_values(self) -> PerturbHDConformanceCell:
        error = abs(self.actual - self.official)
        expected_tolerance = 1e-6
        if self.metric == "recall_at_fdr" and self.tie_path:
            expected_tolerance = 1e-3
        if not math.isclose(self.absolute_error, error, rel_tol=0, abs_tol=1e-15):
            raise ValueError("conformance absolute_error does not match actual and official")
        if self.tolerance != expected_tolerance:
            raise ValueError("conformance tolerance does not match metric and tie path")
        displayed_match = round(self.actual, 3) == round(self.official, 3)
        if self.displayed_match != displayed_match:
            raise ValueError("conformance displayed_match is inconsistent")
        expected_pass = error <= expected_tolerance
        if self.passed != expected_pass:
            raise ValueError("conformance passed flag is inconsistent")
        if self.metric == "recall_at_fdr" and self.tie_path:
            if self.monte_carlo_standard_error is None:
                raise ValueError("tie-path FDR cells require Monte Carlo standard error")
        elif self.monte_carlo_standard_error is not None:
            raise ValueError("only tie-path FDR cells carry Monte Carlo standard error")
        return self


class PerturbHDConformanceUnit(BaseModel):
    model_config = StrictModel

    unit_id: NonEmpty
    official_aligned_rows: int = Field(gt=0)
    perturbations: int = Field(gt=0)
    phenotypes: int = Field(gt=0)
    official_evaluated_streams: tuple[NonEmpty, ...]

    @model_validator(mode="after")
    def stream_set_is_frozen(self) -> PerturbHDConformanceUnit:
        if self.official_evaluated_streams != OFFICIAL_EVALUATED_STREAMS:
            raise ValueError("conformance unit does not contain the official stream set")
        return self


class PerturbHDConformanceEnvironment(BaseModel):
    model_config = StrictModel

    python: Literal["3.12.12"]
    numpy: Literal["2.5.1"]
    pandas: Literal["3.0.5"]
    pyarrow: Literal["25.0.1"]
    monte_carlo_error_repeats: Literal["10"]


class PerturbHDConformanceReport(BaseModel):
    model_config = StrictModel

    schema_version: Literal[1] = SCHEMA_VERSION
    status: Literal["passed", "failed"]
    upstream_revision: Literal["36620ca45f18fb088dd894cea5336744524dff0a"]
    analysis_archive_digest: Literal[
        "sha256:0942c05115461f21d1bf2ced4eafa977c5ad43f8ac371c0345cdbfab7d882954"
    ]
    adapter_revision: Literal["alphaapollo-perturbhd-conformance-v1"]
    metric_implementation_digest: Literal[
        "sha256:543e0a971bf68627be22013d3e1686e65136133455a88ab277ae5b75dd7332c0"
    ]
    strategy: Literal["tabpfn_100pcs"] = "tabpfn_100pcs"
    environment: PerturbHDConformanceEnvironment
    units: tuple[PerturbHDConformanceUnit, ...] = ()
    cells: tuple[PerturbHDConformanceCell, ...] = ()
    errors: tuple[NonEmpty, ...] = ()

    @model_validator(mode="after")
    def status_matches_evidence(self) -> PerturbHDConformanceReport:
        expected_units = {unit_id(dataset, seed) for dataset in DATASET_IDS for seed in range(1, 4)}
        observed_unit_ids = tuple(unit.unit_id for unit in self.units)
        observed_units = set(observed_unit_ids)
        expected_cells = {
            (dataset, method, metric)
            for dataset in DATASET_IDS
            for method in DISPLAY_METHODS
            for metric in ("recall_at_budget", "recall_at_fdr")
        }
        observed_cell_keys = tuple(
            (cell.dataset_id, cell.method, cell.metric) for cell in self.cells
        )
        if len(observed_unit_ids) != len(observed_units):
            raise ValueError("conformance report contains duplicate units")
        if len(observed_cell_keys) != len(set(observed_cell_keys)):
            raise ValueError("conformance report contains duplicate cells")
        successful = (
            observed_units == expected_units
            and len(observed_unit_ids) == len(observed_units) == 12
            and len(self.cells) == 56
            and set(observed_cell_keys) == expected_cells
            and len(observed_cell_keys) == len(set(observed_cell_keys))
            and all(cell.passed for cell in self.cells)
            and not self.errors
        )
        if (self.status == "passed") != successful:
            raise ValueError("conformance status does not match units, cells, and errors")
        if self.status == "failed" and not self.errors and all(cell.passed for cell in self.cells):
            raise ValueError("failed conformance report requires errors or a failed cell")
        return self

    @property
    def digest(self) -> str:
        return canonical_digest(self.model_dump(mode="json"))


# ---- Safe loading and public handoff resolution ----------------------------------


def load_contract(path: Path, model: type[ContractModel]) -> ContractModel:
    payload = _read_regular_bytes(path, max_bytes=_MAX_CONTRACT_INPUT_BYTES)
    try:
        json.loads(payload, object_pairs_hook=_reject_duplicate_pairs)
        return model.model_validate_json(payload)
    except ValueError as exc:
        raise ValueError(f"cannot read contract {path.name}: {exc}") from exc


def load_conformance_report(path: Path) -> PerturbHDConformanceReport:
    return load_contract(path, PerturbHDConformanceReport)


def resolve_task(binding: PerturbHDTaskBinding, *, root: Path) -> TaskPackage:
    package, _ = resolve_task_handoff(binding, root=root)
    return package


def resolve_task_handoff(
    binding: PerturbHDTaskBinding,
    *,
    root: Path,
) -> tuple[TaskPackage, tuple[dict[str, str], ...]]:
    contract = _load_pinned_contract(binding.task_contract, PerturbHDTaskContract, root=root)
    index = _load_pinned_contract(binding.candidate_index, PerturbHDCandidateIndex, root=root)
    split = _load_pinned_contract(binding.split_manifest, PerturbHDSplitManifest, root=root)
    public_rows = _read_public_rows(_read_pinned_bytes(binding.public_tasks, root=root))
    return _validate_task_handoff(binding, contract, index, split, public_rows)


def resolve_ready_task_handoff(
    manifest: PerturbHDFreezeManifest,
    binding: PerturbHDTaskBinding,
    *,
    root: Path,
) -> tuple[TaskPackage, tuple[dict[str, str], ...]]:
    """Resolve one public unit only when it matches the Ready freeze attestation."""

    if not isinstance(manifest, PerturbHDFreezeManifest):
        raise TypeError("manifest must be a PerturbHDFreezeManifest")
    if not isinstance(binding, PerturbHDTaskBinding):
        raise TypeError("binding must be a PerturbHDTaskBinding")
    frozen = next((unit for unit in manifest.units if unit.unit_id == binding.unit_id), None)
    if frozen is None:
        raise ValueError("task binding unit is not present in the Ready freeze manifest")
    contract = _load_pinned_contract(binding.task_contract, PerturbHDTaskContract, root=root)
    index = _load_pinned_contract(binding.candidate_index, PerturbHDCandidateIndex, root=root)
    split = _load_pinned_contract(binding.split_manifest, PerturbHDSplitManifest, root=root)
    public_rows = _read_public_rows(_read_pinned_bytes(binding.public_tasks, root=root))
    if (
        contract.digest != frozen.task_contract_digest
        or index.digest != frozen.candidate_index_digest
        or len(index.rows) != frozen.candidate_index_rows
        or split.digest != frozen.split_manifest_digest
        or binding.public_tasks.sha256 != frozen.public_tasks_digest
        or contract.phenotype_ids != frozen.phenotype_ids
    ):
        raise ValueError("task binding does not match the Ready freeze manifest")
    return _validate_task_handoff(binding, contract, index, split, public_rows)


def _validate_task_handoff(
    binding: PerturbHDTaskBinding,
    contract: PerturbHDTaskContract,
    index: PerturbHDCandidateIndex,
    split: PerturbHDSplitManifest,
    public_rows: tuple[dict[str, str], ...],
) -> tuple[TaskPackage, tuple[dict[str, str], ...]]:
    if binding.unit_id != contract.unit_id or binding.unit_id != split.unit_id:
        raise ValueError("task binding unit does not match its contracts")
    if split.digest != contract.split_manifest_digest:
        raise ValueError("split manifest digest does not match task contract")
    if split.test_perturbations != contract.test_perturbation_ids:
        raise ValueError("task test perturbations do not match the split manifest")
    expected_rows = tuple(
        {"row_id": str(row.position), "pert": row.pert, "pheno": row.pheno} for row in index.rows
    )
    if public_rows != expected_rows:
        raise ValueError("public tasks do not exactly match the frozen candidate index")
    return contract.to_task_package(index), public_rows


def _load_pinned_contract(
    binding: PerturbHDPinnedFile,
    model: type[ContractModel],
    *,
    root: Path,
) -> ContractModel:
    payload = _read_pinned_bytes(binding, root=root)
    try:
        json.loads(payload, object_pairs_hook=_reject_duplicate_pairs)
        return model.model_validate_json(payload)
    except ValueError as exc:
        raise ValueError(f"cannot read contract {binding.path.name}: {exc}") from exc


def _read_pinned_bytes(binding: PerturbHDPinnedFile, *, root: Path) -> bytes:
    return _read_relative_regular_bytes(
        root,
        binding.path,
        expected_size=binding.size_bytes,
        expected_digest=binding.sha256,
        max_bytes=_MAX_CONTRACT_INPUT_BYTES,
    )


def _read_relative_regular_bytes(
    root: Path,
    path: Path,
    *,
    expected_size: int,
    expected_digest: str,
    max_bytes: int,
) -> bytes:
    root = Path(root).expanduser()
    if not root.is_absolute():
        raise ValueError("task binding root must be absolute")
    directory_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        directory_descriptor = os.open(root, directory_flags)
    except OSError as exc:
        raise FileNotFoundError("task binding root is missing or unsafe") from exc
    try:
        for part in path.parts[:-1]:
            try:
                child = os.open(part, directory_flags, dir_fd=directory_descriptor)
            except OSError as exc:
                raise FileNotFoundError("task binding path is missing or unsafe") from exc
            os.close(directory_descriptor)
            directory_descriptor = child
        name = path.name
        try:
            before = os.stat(name, dir_fd=directory_descriptor, follow_symlinks=False)
            descriptor = os.open(
                name,
                os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0),
                dir_fd=directory_descriptor,
            )
        except OSError as exc:
            raise FileNotFoundError(f"contract input is missing or unsafe: {name}") from exc
        try:
            opened = os.fstat(descriptor)
            if not stat.S_ISREG(opened.st_mode):
                raise FileNotFoundError(f"contract input is not a regular file: {name}")
            if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
                raise RuntimeError(f"contract input changed while opening: {name}")
            if opened.st_size > max_bytes:
                raise ValueError(f"contract input exceeds its size limit: {name}")
            if opened.st_size != expected_size:
                raise ValueError(f"contract input size does not match binding: {name}")
            with os.fdopen(descriptor, "rb", closefd=False) as handle:
                payload = handle.read(max_bytes + 1)
            after = os.fstat(descriptor)
            if (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) != (
                opened.st_dev,
                opened.st_ino,
                opened.st_size,
                opened.st_mtime_ns,
            ):
                raise RuntimeError(f"contract input changed while reading: {name}")
            if len(payload) > max_bytes:
                raise ValueError(f"contract input exceeds its size limit: {name}")
            if _bytes_digest(payload) != expected_digest:
                raise ValueError(f"contract input digest does not match binding: {name}")
            return payload
        finally:
            os.close(descriptor)
    finally:
        os.close(directory_descriptor)


def _read_regular_bytes(
    path: Path,
    *,
    expected_size: int | None = None,
    expected_digest: str | None = None,
    max_bytes: int | None = None,
) -> bytes:
    try:
        before = os.lstat(path)
    except OSError as exc:
        raise FileNotFoundError(f"contract input is missing: {path.name}") from exc
    if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode):
        raise FileNotFoundError(f"contract input is missing or a symlink: {path.name}")
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as exc:
        raise FileNotFoundError(f"contract input is missing or a symlink: {path.name}") from exc
    try:
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode):
            raise FileNotFoundError(f"contract input is not a regular file: {path.name}")
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise RuntimeError(f"contract input changed while opening: {path.name}")
        if max_bytes is not None and opened.st_size > max_bytes:
            raise ValueError(f"contract input exceeds its size limit: {path.name}")
        if expected_size is not None and opened.st_size != expected_size:
            raise ValueError(f"contract input size does not match binding: {path.name}")
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            payload = handle.read() if max_bytes is None else handle.read(max_bytes + 1)
        after = os.fstat(descriptor)
        if (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) != (
            opened.st_dev,
            opened.st_ino,
            opened.st_size,
            opened.st_mtime_ns,
        ):
            raise RuntimeError(f"contract input changed while reading: {path.name}")
        if max_bytes is not None and len(payload) > max_bytes:
            raise ValueError(f"contract input exceeds its size limit: {path.name}")
        if expected_digest is not None and _bytes_digest(payload) != expected_digest:
            raise ValueError(f"contract input digest does not match binding: {path.name}")
        return payload
    finally:
        os.close(descriptor)


def _bytes_digest(payload: bytes) -> str:
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def _read_public_rows(payload: bytes) -> tuple[dict[str, str], ...]:
    try:
        lines = payload.decode("utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise ValueError("public tasks are not valid UTF-8") from exc
    rows: list[dict[str, str]] = []
    for position, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            row = json.loads(line, object_pairs_hook=_reject_duplicate_pairs)
        except json.JSONDecodeError as exc:
            raise ValueError(f"public task row {position} is not JSON") from exc
        except ValueError as exc:
            raise ValueError(f"public task row {position}: {exc}") from exc
        if not isinstance(row, dict) or set(row) != set(PUBLIC_FIELDS):
            raise ValueError(f"public task row {position} requires exactly {PUBLIC_FIELDS}")
        if any(not isinstance(value, str) for value in row.values()):
            raise TypeError(f"public task row {position} values must be strings")
        rows.append(row)
    if not rows:
        raise ValueError("public tasks must not be empty")
    return tuple(rows)


def _reject_duplicate_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"JSON object contains duplicate key {key!r}")
        result[key] = value
    return result


SCHEMA_MODELS: dict[str, type[BaseModel]] = {
    "perturbhd_candidate_index": PerturbHDCandidateIndex,
    "perturbhd_conformance_report": PerturbHDConformanceReport,
    "perturbhd_evaluator_binding": PerturbHDEvaluatorBinding,
    "perturbhd_evaluator_build_manifest": PerturbHDEvaluatorBuildManifest,
    "perturbhd_evaluator_image_report": PerturbHDEvaluatorImageReport,
    "perturbhd_freeze_decision": PerturbHDFreezeDecision,
    "perturbhd_freeze_manifest": PerturbHDFreezeManifest,
    "perturbhd_reconstruction_report": PerturbHDReconstructionReport,
    "perturbhd_scale_report": PerturbHDScaleReport,
    "perturbhd_source_registry": PerturbHDSourceRegistry,
    "perturbhd_source_verification_report": PerturbHDSourceVerificationReport,
    "perturbhd_split_build_report": PerturbHDSplitBuildReport,
    "perturbhd_split_generation_receipt": PerturbHDSplitGenerationReceipt,
    "perturbhd_split_manifest": PerturbHDSplitManifest,
    "perturbhd_task_binding": PerturbHDTaskBinding,
    "perturbhd_task_contract": PerturbHDTaskContract,
}

__all__ = [
    "CANONICAL_METRIC_IMPLEMENTATION_DIGEST",
    "CELL_LINES",
    "DATASET_IDS",
    "DISPLAY_METHODS",
    "FREEZE_SOURCE_IDS",
    "GATE_A_SOURCE_IDS",
    "GATE_B_SOURCE_IDS",
    "OFFICIAL_EVALUATED_STREAMS",
    "PROTECTED_FIELDS",
    "PUBLIC_FIELDS",
    "REPRESENTATIVE_SOURCE_IDS",
    "SPLIT_ENVIRONMENT_DIGEST",
    "SPLIT_ENVIRONMENT_IDENTITY",
    "SPLIT_GENERATION_SOURCE_IDS",
    "SPLIT_RUNNER_REVISION",
    "SCHEMA_MODELS",
    "SOURCE_IDS",
    "CandidateIndexRow",
    "PerturbHDCandidateIndex",
    "PerturbHDConformanceCell",
    "PerturbHDConformanceEnvironment",
    "PerturbHDConformanceReport",
    "PerturbHDConformanceUnit",
    "PerturbHDEvaluatorBinding",
    "PerturbHDEvaluatorBuildManifest",
    "PerturbHDEvaluatorImageReport",
    "PerturbHDFreezeDecision",
    "PerturbHDFreezeManifest",
    "PerturbHDFreezeUnit",
    "PerturbHDReconstructionComparison",
    "PerturbHDReconstructionEnvironment",
    "PerturbHDReconstructionReport",
    "PerturbHDResourceUsage",
    "PerturbHDScaleReport",
    "PerturbHDScaleUnit",
    "PerturbHDPinnedFile",
    "PerturbHDSplitManifest",
    "PerturbHDSplitBuildReport",
    "PerturbHDSplitGenerationReceipt",
    "PerturbHDSplitGenerationUnit",
    "PerturbHDSourceEntry",
    "PerturbHDSourceRegistry",
    "PerturbHDSourceVerificationReport",
    "PerturbHDTaskBinding",
    "PerturbHDTaskContract",
    "SplitMember",
    "SplitManifestEvidence",
    "SourcePolicy",
    "SourceVerificationEntry",
    "canonical_digest",
    "file_digest",
    "load_contract",
    "load_conformance_report",
    "resolve_task",
    "resolve_task_handoff",
    "unit_id",
]
