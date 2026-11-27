from __future__ import annotations

import json
from pathlib import Path

import pytest

from alphadiana.data_preprocess.bio.perturbhd import (
    DISPLAY_METHODS,
    OFFICIAL_EVALUATED_STREAMS,
    PROTECTED_FIELDS,
    PUBLIC_FIELDS,
    SPLIT_ENVIRONMENT_DIGEST,
    SPLIT_RUNNER_REVISION,
    CandidateIndexRow,
    PerturbHDCandidateIndex,
    PerturbHDEvaluatorBinding,
    PerturbHDFreezeManifest,
    PerturbHDFreezeUnit,
    PerturbHDPinnedFile,
    PerturbHDSplitBuildReport,
    PerturbHDSplitGenerationReceipt,
    PerturbHDSplitGenerationUnit,
    PerturbHDSplitManifest,
    PerturbHDTaskBinding,
    PerturbHDTaskContract,
    SplitManifestEvidence,
    SplitMember,
    canonical_digest,
    file_digest,
    load_contract,
    resolve_ready_task_handoff,
    resolve_task,
)
from alphadiana.data_preprocess.bio.perturbhd.contracts import _MAX_CONTRACT_INPUT_BYTES
from alphadiana.data_preprocess.bio.task_package import TaskPackage, check_state_compatibility

ROOT = Path(__file__).resolve().parents[5]
FIXTURES = Path(__file__).with_name("fixtures")
SHA_A = f"sha256:{'a' * 64}"
SHA_B = f"sha256:{'b' * 64}"
SHA_C = f"sha256:{'c' * 64}"
UPSTREAM = "36620ca45f18fb088dd894cea5336744524dff0a"
UNIT = "nadig_hepg2_essential_full-seed1"


def test_contract_reader_rejects_oversized_input_before_json_parsing(tmp_path: Path) -> None:
    path = tmp_path / "oversized.json"
    with path.open("wb") as handle:
        handle.truncate(_MAX_CONTRACT_INPUT_BYTES + 1)

    with pytest.raises(ValueError, match="size limit"):
        load_contract(path, PerturbHDTaskContract)


def _index() -> PerturbHDCandidateIndex:
    return PerturbHDCandidateIndex(
        unit_id=UNIT,
        rows=(
            CandidateIndexRow(position=0, pert="IRF1", pheno="HALLMARK_INTERFERON_GAMMA"),
            CandidateIndexRow(position=1, pert="STAT1", pheno="HALLMARK_INTERFERON_GAMMA"),
        ),
    )


def _split() -> PerturbHDSplitManifest:
    return PerturbHDSplitManifest(
        unit_id=UNIT,
        dataset_id="nadig_hepg2_essential_full",
        seed=1,
        evidence_source="artifact-derived",
        generator_revision="perturb-hd-artifact-split-v1",
        environment_digest=SHA_A,
        members=(
            SplitMember(perturbation="CTRL", split="train"),
            SplitMember(perturbation="IRF1", split="test"),
            SplitMember(perturbation="STAT1", split="test"),
            SplitMember(perturbation="TP53", split="val"),
        ),
    )


def _contract(index: PerturbHDCandidateIndex, split: PerturbHDSplitManifest):
    package = TaskPackage(
        task_id=UNIT,
        upstream_revision=UPSTREAM,
        split="simulation-seed-1",
        evaluation_index=tuple(row.key for row in index.rows),
        evaluator_contract_digest=SHA_C,
        datasets=("nadig_hepg2_essential_full",),
    )
    return PerturbHDTaskContract(
        unit_id=UNIT,
        dataset_id="nadig_hepg2_essential_full",
        cell_line="HepG2",
        split_seed=1,
        replicate_mode="technical",
        upstream_revision=UPSTREAM,
        source_registry_digest=SHA_B,
        phenotype_collection="MSigDB-2023.1.Hs-h.all",
        split_manifest_digest=split.digest,
        candidate_index_digest=index.digest,
        candidate_index_rows=len(index.rows),
        evaluator_contract_digest=SHA_C,
        task_package_digest=package.digest,
        public_field_allowlist=PUBLIC_FIELDS,
        protected_field_list=PROTECTED_FIELDS,
        test_perturbation_ids=split.test_perturbations,
        phenotype_ids=("HALLMARK_INTERFERON_GAMMA",),
    )


def _write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _pin(path: Path, *, root: Path) -> PerturbHDPinnedFile:
    return PerturbHDPinnedFile(
        path=path.relative_to(root),
        size_bytes=path.stat().st_size,
        sha256=file_digest(path),
    )


def _synthetic_freeze_attestation(
    binding: PerturbHDTaskBinding,
    *,
    root: Path,
) -> PerturbHDFreezeManifest:
    contract = load_contract(root / binding.task_contract.path, PerturbHDTaskContract)
    index = load_contract(root / binding.candidate_index.path, PerturbHDCandidateIndex)
    split = load_contract(root / binding.split_manifest.path, PerturbHDSplitManifest)
    frozen = PerturbHDFreezeUnit.model_construct(
        unit_id=binding.unit_id,
        phenotype_ids=contract.phenotype_ids,
        candidate_index_rows=len(index.rows),
        task_contract_digest=contract.digest,
        candidate_index_digest=index.digest,
        split_manifest_digest=split.digest,
        public_tasks_digest=binding.public_tasks.sha256,
        evaluator_build_manifest_digest=SHA_A,
        evaluator_binding_digest=SHA_B,
        evaluator_image_report_digest=SHA_C,
    )
    return PerturbHDFreezeManifest.model_construct(units=(frozen,))


def test_public_contract_is_model_independent_and_round_trips_to_task_package() -> None:
    index, split = _index(), _split()
    contract = _contract(index, split)

    package = contract.to_task_package(index)
    serialized = contract.model_dump_json()

    assert package.evaluation_index == tuple(row.key for row in index.rows)
    assert package.digest == contract.task_package_digest
    for forbidden in ("checkpoint", "model", "image", "path"):
        assert forbidden not in serialized.lower()
    assert contract.protected_field_list == PROTECTED_FIELDS


def test_frozen_streams_and_display_methods_are_distinct_contracts() -> None:
    assert len(OFFICIAL_EVALUATED_STREAMS) == 12
    assert len(DISPLAY_METHODS) == 7
    assert "gears-RidgeCV" in OFFICIAL_EVALUATED_STREAMS
    assert "GEARS" in DISPLAY_METHODS


def test_candidate_index_requires_contiguous_unique_order() -> None:
    with pytest.raises(ValueError, match="contiguous"):
        PerturbHDCandidateIndex(
            unit_id=UNIT,
            rows=(CandidateIndexRow(position=1, pert="STAT1", pheno="H"),),
        )
    with pytest.raises(ValueError, match="duplicate"):
        PerturbHDCandidateIndex(
            unit_id=UNIT,
            rows=(
                CandidateIndexRow(position=0, pert="STAT1", pheno="H"),
                CandidateIndexRow(position=1, pert="STAT1", pheno="H"),
            ),
        )


def test_split_manifest_requires_complete_disjoint_sorted_membership() -> None:
    with pytest.raises(ValueError, match="train, val, and test"):
        PerturbHDSplitManifest(
            unit_id=UNIT,
            dataset_id="nadig_hepg2_essential_full",
            seed=1,
            evidence_source="artifact-derived",
            generator_revision="fixture",
            environment_digest=SHA_A,
            members=(SplitMember(perturbation="STAT1", split="test"),),
        )
    with pytest.raises(ValueError, match="sorted"):
        PerturbHDSplitManifest(
            unit_id=UNIT,
            dataset_id="nadig_hepg2_essential_full",
            seed=1,
            evidence_source="artifact-derived",
            generator_revision="fixture",
            environment_digest=SHA_A,
            members=(
                SplitMember(perturbation="STAT1", split="test"),
                SplitMember(perturbation="CTRL", split="train"),
                SplitMember(perturbation="TP53", split="val"),
            ),
        )


def test_official_split_build_requires_owned_generation_receipt() -> None:
    units = tuple(
        PerturbHDSplitGenerationUnit(
            unit_id=f"{dataset}-seed{seed}",
            input_dataset_digest=SHA_A,
            output_manifest_digest=SHA_B,
        )
        for dataset in (
            "replogle_k562_essential_full",
            "replogle_rpe1_essential_full",
            "nadig_hepg2_essential_full",
            "nadig_jurkat_essential_full",
        )
        for seed in (1, 2, 3)
    )
    receipt = PerturbHDSplitGenerationReceipt(
        status="passed",
        generator_revision="cell-gears==0.1.2",
        runner_revision=SPLIT_RUNNER_REVISION,
        environment_digest=SPLIT_ENVIRONMENT_DIGEST,
        source_verification_report_digest=SHA_C,
        reference_split_build_digest=SHA_A,
        units=units,
    )
    from alphadiana.data_preprocess.bio.perturbhd.contracts import (
        LEGACY_SPLIT_ENVIRONMENT_DIGEST,
        LEGACY_SPLIT_RUNNER_REVISION,
        canonical_digest,
    )

    assert receipt.schema_version == 2
    for revision in (
        "sha256:ca118c1cbf5b26af44eafbb01fa42a0ae0755c85f135cbb04370820f5f53c224",
        "sha256:4bcfaee1a536ddd39b0baaa690480b6f3050a4daeeb0a15f8a530bf23bdebf2b",
        "sha256:e8712ae74c6bf0a33e0efda3859802b4a1dc928be2a1eb82aa1fc471a13582b3",
    ):
        previous_v2 = {**receipt.model_dump(mode="json"), "runner_revision": revision}
        reopened_v2 = PerturbHDSplitGenerationReceipt.model_validate_json(json.dumps(previous_v2))
        assert reopened_v2.model_dump(mode="json") == previous_v2
        assert reopened_v2.digest == canonical_digest(previous_v2)
    historical = {
        **receipt.model_dump(mode="json"),
        "schema_version": 1,
        "runner_revision": LEGACY_SPLIT_RUNNER_REVISION,
        "environment_digest": LEGACY_SPLIT_ENVIRONMENT_DIGEST,
    }
    reopened = PerturbHDSplitGenerationReceipt.model_validate_json(json.dumps(historical))
    assert reopened.model_dump(mode="json") == historical
    assert reopened.digest == canonical_digest(historical)
    with pytest.raises(ValueError, match="owned runner revision"):
        PerturbHDSplitGenerationReceipt.model_validate_json(json.dumps({**historical, "schema_version": 2}))
    evidence = tuple(
        SplitManifestEvidence(
            unit_id=unit.unit_id,
            manifest_digest=unit.output_manifest_digest,
            member_count=3,
            train_count=1,
            val_count=1,
            test_count=1,
            evidence_source="official",
            reference_manifest_digest=SHA_C,
            membership_match=True,
        )
        for unit in units
    )

    with pytest.raises(ValueError, match="owned generation receipt"):
        PerturbHDSplitBuildReport(
            status="passed",
            source_registry_digest=SHA_A,
            source_verification_report_digest=SHA_C,
            reference_split_build_digest=SHA_A,
            manifests=evidence,
        )

    report = PerturbHDSplitBuildReport(
        status="passed",
        source_registry_digest=SHA_A,
        source_verification_report_digest=SHA_C,
        reference_split_build_digest=SHA_A,
        split_generation_receipt_digest=receipt.digest,
        manifests=evidence,
    )

    assert report.status == "passed"

    with pytest.raises(ValueError, match="owned runner revision"):
        PerturbHDSplitGenerationReceipt.model_validate(
            receipt.model_copy(update={"runner_revision": SHA_A}).model_dump()
        )


def test_evaluator_binding_rejects_mutable_image_tags() -> None:
    with pytest.raises(ValueError, match="OCI sha256 digest"):
        PerturbHDEvaluatorBinding(
            evaluator_contract_digest=SHA_A,
            grading_config_digest=SHA_B,
            image_reference="localhost/perturbhd:v1",
        )


@pytest.mark.parametrize(
    "path",
    [Path("/host/private/task.json"), Path("../task.json"), Path(r"public\task.json")],
)
def test_task_binding_rejects_nonportable_paths(path: Path) -> None:
    with pytest.raises(ValueError, match="safe relative path"):
        PerturbHDPinnedFile(path=path, size_bytes=1, sha256=SHA_A)


def test_resolver_checks_all_digests_and_never_filters_candidates(tmp_path: Path) -> None:
    index, split = _index(), _split()
    contract = _contract(index, split)
    contract_path = tmp_path / "task-contract.json"
    index_path = tmp_path / "candidate-index.json"
    split_path = tmp_path / "split.json"
    public_path = tmp_path / "tasks.jsonl"
    _write_json(contract_path, contract.model_dump(mode="json"))
    _write_json(index_path, index.model_dump(mode="json"))
    _write_json(split_path, split.model_dump(mode="json"))
    public_path.write_text(
        '{"row_id":"0","pert":"IRF1","pheno":"HALLMARK_INTERFERON_GAMMA"}\n'
        '{"row_id":"1","pert":"STAT1","pheno":"HALLMARK_INTERFERON_GAMMA"}\n',
        encoding="utf-8",
    )
    binding = PerturbHDTaskBinding(
        unit_id=UNIT,
        task_contract=_pin(contract_path, root=tmp_path),
        candidate_index=_pin(index_path, root=tmp_path),
        split_manifest=_pin(split_path, root=tmp_path),
        public_tasks=_pin(public_path, root=tmp_path),
    )

    package = resolve_task(binding, root=tmp_path)

    assert len(package.evaluation_index) == 2
    public_path.write_text(public_path.read_text(encoding="utf-8").replace("IRF1", "IRF2"))
    with pytest.raises(ValueError, match="contract input digest does not match binding"):
        resolve_task(binding, root=tmp_path)


@pytest.mark.parametrize(
    "field",
    ["task_contract", "candidate_index", "split_manifest", "public_tasks"],
)
def test_resolver_pins_every_handoff_file(tmp_path: Path, field: str) -> None:
    index, split = _index(), _split()
    contract = _contract(index, split)
    paths = {
        "task_contract": tmp_path / "task-contract.json",
        "candidate_index": tmp_path / "candidate-index.json",
        "split_manifest": tmp_path / "split.json",
        "public_tasks": tmp_path / "tasks.jsonl",
    }
    _write_json(paths["task_contract"], contract.model_dump(mode="json"))
    _write_json(paths["candidate_index"], index.model_dump(mode="json"))
    _write_json(paths["split_manifest"], split.model_dump(mode="json"))
    paths["public_tasks"].write_text(
        '{"row_id":"0","pert":"IRF1","pheno":"HALLMARK_INTERFERON_GAMMA"}\n'
        '{"row_id":"1","pert":"STAT1","pheno":"HALLMARK_INTERFERON_GAMMA"}\n',
        encoding="utf-8",
    )
    binding = PerturbHDTaskBinding(
        unit_id=UNIT,
        **{name: _pin(path, root=tmp_path) for name, path in paths.items()},
    )
    paths[field].write_bytes(paths[field].read_bytes() + b"\n")

    with pytest.raises(ValueError, match="size does not match binding"):
        resolve_task(binding, root=tmp_path)


@pytest.mark.parametrize(
    "rows",
    [
        ('{"row_id":"0","pert":"STAT1","pheno":"HALLMARK_INTERFERON_GAMMA"}\n',),
        (
            '{"row_id":"1","pert":"IRF1","pheno":"HALLMARK_INTERFERON_GAMMA"}\n',
            '{"row_id":"0","pert":"STAT1","pheno":"HALLMARK_INTERFERON_GAMMA"}\n',
        ),
        (
            '{"row_id":"0","pert":"STAT1","pheno":"HALLMARK_INTERFERON_GAMMA","hit":true}\n',
            '{"row_id":"1","pert":"IRF1","pheno":"HALLMARK_INTERFERON_GAMMA"}\n',
        ),
        (
            '{"row_id":"0","pert":"PROTECTED_VALUE","pert":"STAT1",'
            '"pheno":"HALLMARK_INTERFERON_GAMMA"}\n',
            '{"row_id":"1","pert":"IRF1","pheno":"HALLMARK_INTERFERON_GAMMA"}\n',
        ),
    ],
)
def test_resolver_rejects_public_rows_that_do_not_exactly_match_index(
    tmp_path: Path, rows: tuple[str, ...]
) -> None:
    index, split = _index(), _split()
    contract = _contract(index, split)
    contract_path = tmp_path / "task-contract.json"
    index_path = tmp_path / "candidate-index.json"
    split_path = tmp_path / "split.json"
    public_path = tmp_path / "tasks.jsonl"
    _write_json(contract_path, contract.model_dump(mode="json"))
    _write_json(index_path, index.model_dump(mode="json"))
    _write_json(split_path, split.model_dump(mode="json"))
    public_path.write_text("".join(rows), encoding="utf-8")
    binding = PerturbHDTaskBinding(
        unit_id=UNIT,
        task_contract=_pin(contract_path, root=tmp_path),
        candidate_index=_pin(index_path, root=tmp_path),
        split_manifest=_pin(split_path, root=tmp_path),
        public_tasks=_pin(public_path, root=tmp_path),
    )

    with pytest.raises(ValueError, match="public task"):
        resolve_task(binding, root=tmp_path)


def test_contract_loader_rejects_duplicate_json_keys(tmp_path: Path) -> None:
    contract_path = tmp_path / "contract.json"
    payload = (FIXTURES / "task_contract_v1.json").read_text(encoding="utf-8")
    contract_path.write_text(
        payload.replace('"schema_version": 1', '"schema_version": 1, "schema_version": 1'),
        encoding="utf-8",
    )
    for filename in (
        "candidate_index_v1.json",
        "split_manifest_v1.json",
        "public_tasks_v1.jsonl",
    ):
        (tmp_path / filename).write_bytes((FIXTURES / filename).read_bytes())

    binding = PerturbHDTaskBinding(
        unit_id=UNIT,
        task_contract=_pin(contract_path, root=tmp_path),
        candidate_index=_pin(tmp_path / "candidate_index_v1.json", root=tmp_path),
        split_manifest=_pin(tmp_path / "split_manifest_v1.json", root=tmp_path),
        public_tasks=_pin(tmp_path / "public_tasks_v1.jsonl", root=tmp_path),
    )

    with pytest.raises(ValueError, match="duplicate key 'schema_version'"):
        resolve_task(binding, root=tmp_path)


def test_resolver_rejects_symlinked_contracts(tmp_path: Path) -> None:
    target = tmp_path / "target.json"
    target.write_text("{}", encoding="utf-8")
    symlink = tmp_path / "link.json"
    symlink.symlink_to(target)
    binding = PerturbHDTaskBinding(
        unit_id=UNIT,
        task_contract=PerturbHDPinnedFile(path=Path("link.json"), size_bytes=2, sha256=SHA_A),
        candidate_index=_pin(target, root=tmp_path),
        split_manifest=_pin(target, root=tmp_path),
        public_tasks=_pin(target, root=tmp_path),
    )

    with pytest.raises(FileNotFoundError, match="unsafe"):
        resolve_task(binding, root=tmp_path)


def test_committed_handoff_fixture_resolves_without_protected_outcomes() -> None:
    contract_path = FIXTURES / "task_contract_v1.json"
    index_path = FIXTURES / "candidate_index_v1.json"
    split_path = FIXTURES / "split_manifest_v1.json"
    public_path = FIXTURES / "public_tasks_v1.jsonl"
    binding = PerturbHDTaskBinding(
        unit_id=UNIT,
        task_contract=_pin(contract_path, root=FIXTURES),
        candidate_index=_pin(index_path, root=FIXTURES),
        split_manifest=_pin(split_path, root=FIXTURES),
        public_tasks=_pin(public_path, root=FIXTURES),
    )

    package = resolve_task(binding, root=FIXTURES)

    assert package.task_id == UNIT
    assert len(package.evaluation_index) == 2
    public_bytes = public_path.read_text(encoding="utf-8").lower()
    assert not any(field in public_bytes for field in PROTECTED_FIELDS)


def test_ready_resolver_returns_the_complete_verified_handoff() -> None:
    binding = PerturbHDTaskBinding(
        unit_id=UNIT,
        task_contract=_pin(FIXTURES / "task_contract_v1.json", root=FIXTURES),
        candidate_index=_pin(FIXTURES / "candidate_index_v1.json", root=FIXTURES),
        split_manifest=_pin(FIXTURES / "split_manifest_v1.json", root=FIXTURES),
        public_tasks=_pin(FIXTURES / "public_tasks_v1.jsonl", root=FIXTURES),
    )

    package, rows = resolve_ready_task_handoff(
        _synthetic_freeze_attestation(binding, root=FIXTURES),
        binding,
        root=FIXTURES,
    )

    assert package.task_id == UNIT
    assert rows == (
        {"row_id": "0", "pert": "IRF1", "pheno": "HALLMARK_INTERFERON_GAMMA"},
        {"row_id": "1", "pert": "STAT1", "pheno": "HALLMARK_INTERFERON_GAMMA"},
    )
    assert tuple(item.to_dict() for item in package.evaluation_index) == (
        {"pert": "IRF1", "pheno": "HALLMARK_INTERFERON_GAMMA"},
        {"pert": "STAT1", "pheno": "HALLMARK_INTERFERON_GAMMA"},
    )


def test_ready_handoff_rejects_public_tasks_not_attested_by_freeze() -> None:
    binding = PerturbHDTaskBinding(
        unit_id=UNIT,
        task_contract=_pin(FIXTURES / "task_contract_v1.json", root=FIXTURES),
        candidate_index=_pin(FIXTURES / "candidate_index_v1.json", root=FIXTURES),
        split_manifest=_pin(FIXTURES / "split_manifest_v1.json", root=FIXTURES),
        public_tasks=_pin(FIXTURES / "public_tasks_v1.jsonl", root=FIXTURES),
    )
    manifest = _synthetic_freeze_attestation(binding, root=FIXTURES)
    frozen = manifest.units[0].model_copy(update={"public_tasks_digest": SHA_A})
    mismatched = manifest.model_copy(update={"units": (frozen,)})

    with pytest.raises(ValueError, match="Ready freeze manifest"):
        resolve_ready_task_handoff(mismatched, binding, root=FIXTURES)


def test_checkpoint_consumer_computes_coverage_and_overlap_without_mutating_index() -> None:
    contract = PerturbHDTaskContract.model_validate_json(
        (FIXTURES / "task_contract_v1.json").read_bytes()
    )
    index = PerturbHDCandidateIndex.model_validate_json(
        (FIXTURES / "candidate_index_v1.json").read_bytes()
    )
    original = index.model_dump_json()
    checkpoint_supported = {"STAT1", "UNUSED"}
    checkpoint_training = {"CTRL", "IRF1"}

    report = check_state_compatibility(
        contract.to_task_package(index),
        checkpoint_supported,
        checkpoint_revision="state-checkpoint",
        checkpoint_training_perturbations=checkpoint_training,
    )

    assert report.missing_perturbations == ("IRF1",)
    assert report.training_overlap_perturbations == ("IRF1",)
    assert index.model_dump_json() == original


@pytest.mark.parametrize("value", ["", " ", "STAT 1", " STAT1", "STAT1 "])
def test_candidate_identifiers_reject_empty_or_whitespace_values(value: str) -> None:
    with pytest.raises(ValueError):
        CandidateIndexRow(position=0, pert=value, pheno="HALLMARK_INTERFERON_GAMMA")


def test_contract_digests_are_canonical() -> None:
    left = canonical_digest({"b": 2, "a": 1})
    right = canonical_digest({"a": 1, "b": 2})

    assert left == right
    assert left.startswith("sha256:")
