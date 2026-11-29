"""Build protected profile-prediction evaluator bundles and OCI Containerfiles.

Follows :mod:`alphadiana.data_preprocess.bio.perturbhd.evaluator_image` as the
reference pattern (Blocker 3: ``examples/bio/build_vc_image_a100.sh`` does not
exist in this repository).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

import numpy as np

from alphadiana.scorer.bio import (
    BioProfileGradingConfig,
    PodmanEvaluationSandbox,
    ProfileSubmission,
    load_packaged_profile_grading_config,
    profile_entrypoint,
    profile_metrics,
    profile_models,
    run_profile_aggregate,
    select_de_genes,
)
from alphadiana.scorer.bio.profile_entrypoint import evaluate_profile_request

from .contracts import ProfileEvaluatorBinding, ProfileTaskPackage

_IMAGE_REFERENCE = re.compile(r"^[^\s@]+@sha256:[0-9a-f]{64}$")
_IMAGE_NAME = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9./:_-]*$")
_EXPECTED_BUNDLE_KEYS = frozenset(
    {
        "schema_version",
        "unit_id",
        "grading_config_digest",
        "gene_axis_digest",
        "n_genes",
        "top_k_de",
        "de_selection_method",
        "de_exclude_dropouts",
        "des_status",
        "perturbation_ids",
        "ctrl_mean",
        "train_mean",
        "true_profiles",
        "de_indices",
    }
)


def canonical_profile_grader_bundle_digest() -> str:
    """Compute a deterministic SHA-256 digest over the profile grader source modules."""
    directory = Path(profile_entrypoint.__file__).resolve().parent
    return _grader_bundle_digest(directory)


def validate_protected_profile_bundle(
    bundle: Mapping[str, object],
    *,
    package: ProfileTaskPackage,
    config: BioProfileGradingConfig,
) -> tuple[dict[str, object], ProfileSubmission, dict[str, object]]:
    """Validate that a protected bundle agrees with ``package`` and ``config``."""
    if not isinstance(package, ProfileTaskPackage):
        raise TypeError("package must be a ProfileTaskPackage")
    if not isinstance(config, BioProfileGradingConfig):
        raise TypeError("config must be a BioProfileGradingConfig")
    if package.top_k_de != config.metrics.top_k_de or package.des_status != config.metrics.des_status:
        raise ValueError("package metrics do not match the BioProfileGradingConfig")
    if not isinstance(bundle, Mapping):
        raise TypeError("bundle must be a mapping")

    checked = dict(bundle)
    if set(checked) != _EXPECTED_BUNDLE_KEYS:
        raise ValueError("protected profile evaluator bundle has an unexpected schema")
    if isinstance(checked["schema_version"], bool) or checked["schema_version"] != 1:
        raise ValueError("protected profile evaluator bundle schema_version must be 1")
    if checked["unit_id"] != package.unit_id:
        raise ValueError("bundle unit_id does not match package.unit_id")
    if checked["grading_config_digest"] != config.digest:
        raise ValueError("bundle grading_config_digest does not match config.digest")
    if checked["gene_axis_digest"] != package.gene_axis_digest:
        raise ValueError("bundle gene_axis_digest does not match package.gene_axis_digest")
    if isinstance(checked["n_genes"], bool) or checked["n_genes"] != package.n_genes:
        raise ValueError("bundle n_genes does not match package.n_genes")
    if isinstance(checked["top_k_de"], bool) or checked["top_k_de"] != package.top_k_de:
        raise ValueError("bundle top_k_de does not match package.top_k_de")
    if checked["de_selection_method"] != package.de_selection_method:
        raise ValueError("bundle de_selection_method does not match package.de_selection_method")
    if (
        not isinstance(checked["de_exclude_dropouts"], bool)
        or checked["de_exclude_dropouts"] != package.de_exclude_dropouts
    ):
        raise ValueError("bundle de_exclude_dropouts does not match package.de_exclude_dropouts")
    if checked["des_status"] != package.des_status:
        raise ValueError("bundle des_status does not match package.des_status")
    if checked["perturbation_ids"] != list(package.evaluation_index):
        raise ValueError("bundle perturbation_ids do not match package.evaluation_index")

    ctrl_arr = _finite_1d(checked["ctrl_mean"], package.n_genes, "ctrl_mean")
    _finite_1d(checked["train_mean"], package.n_genes, "train_mean")
    raw_true = checked["true_profiles"]
    if not isinstance(raw_true, dict) or set(raw_true) != set(package.evaluation_index):
        raise ValueError("bundle true_profiles keys must match package.evaluation_index")

    raw_de = checked["de_indices"]
    if not isinstance(raw_de, dict) or set(raw_de) != set(package.evaluation_index):
        raise ValueError("sealed bundle requires explicit de_indices covering evaluation_index")
    for pert in package.evaluation_index:
        true_vec = _finite_1d(raw_true[pert], package.n_genes, f"true_profiles[{pert!r}]")
        indices = raw_de[pert]
        if not isinstance(indices, list) or len(indices) != package.top_k_de:
            raise ValueError("bundle de_indices entry length does not match top_k_de")
        if any(isinstance(i, bool) or not isinstance(i, int) for i in indices):
            raise TypeError("bundle de_indices entries must be integers")
        if len(set(indices)) != len(indices) or min(indices) < 0 or max(indices) >= package.n_genes:
            raise ValueError("bundle de_indices contains duplicate or out-of-range gene indices")
        if package.de_selection_method == "abs_delta":
            expected_de = [
                int(i)
                for i in select_de_genes(
                    ctrl_arr,
                    true_vec,
                    top_k=package.top_k_de,
                    method="abs_delta",
                    exclude_dropouts=package.de_exclude_dropouts,
                ).tolist()
            ]
            if indices != expected_de:
                raise ValueError("bundle de_indices do not match declared abs_delta selection")

    smoke_vec = [float(i) for i in range(package.n_genes)]
    smoke_submission = ProfileSubmission.validate(
        {pert: smoke_vec for pert in package.evaluation_index},
        package.evaluation_index,
        gene_axis_digest=package.gene_axis_digest,
        expected_gene_axis_digest=package.gene_axis_digest,
        expected_n_genes=package.n_genes,
    )
    expected_smoke = evaluate_profile_request(
        checked,
        {"schema_version": 1, "submissions": {"smoke": smoke_submission.to_wire()}},
    )
    return checked, smoke_submission, expected_smoke


def build_protected_profile_bundle(
    *,
    package: ProfileTaskPackage,
    ctrl_mean: np.ndarray,
    train_mean: np.ndarray,
    true_profiles: Mapping[str, np.ndarray],
    de_indices: Mapping[str, Sequence[int]] | None = None,
    config: BioProfileGradingConfig | None = None,
) -> dict[str, object]:
    """Assemble the evaluator-only protected ground-truth JSON bundle.

    Ground truth (``ctrl_mean``, ``train_mean``, ``true_profiles``,
    ``de_indices``) is sealed exclusively inside the evaluator image and must
    never be written to Agent-visible directories.

    When ``package.de_selection_method == "ttest"``, reference ``de_indices``
    computed from single-cell truth via
    ``select_de_genes(..., method="ttest", exclude_dropouts=package.de_exclude_dropouts)``
    are required so mean-only ``abs_delta`` indices cannot silently substitute
    for the declared t-test evaluator contract; callers must compute those
    indices with the same ``exclude_dropouts`` policy recorded on ``package``.
    """
    resolved_config = config if config is not None else load_packaged_profile_grading_config()
    if (
        package.top_k_de != resolved_config.metrics.top_k_de
        or package.des_status != resolved_config.metrics.des_status
    ):
        raise ValueError("package metrics do not match the BioProfileGradingConfig")
    if package.de_selection_method == "ttest" and de_indices is None:
        raise ValueError(
            "de_selection_method='ttest' requires explicit reference de_indices "
            "computed from single-cell ground truth"
        )

    ctrl_arr = _finite_1d(ctrl_mean, package.n_genes, "ctrl_mean")
    train_arr = _finite_1d(train_mean, package.n_genes, "train_mean")

    if set(true_profiles) != set(package.evaluation_index):
        raise ValueError("true_profiles keys must exactly match package.evaluation_index")
    if de_indices is not None and set(de_indices) != set(package.evaluation_index):
        raise ValueError("de_indices keys must exactly match package.evaluation_index")

    serialized_true: dict[str, list[float]] = {}
    serialized_de: dict[str, list[int]] = {}
    for pert in package.evaluation_index:
        vec = _finite_1d(true_profiles[pert], package.n_genes, f"true_profiles[{pert!r}]")
        serialized_true[pert] = [float(x) for x in vec.tolist()]
        if de_indices is not None:
            raw_idx = de_indices[pert]
            if any(isinstance(i, bool) or not isinstance(i, (int, np.integer)) for i in raw_idx):
                raise TypeError("de_indices entries must be integers")
            idx = [int(i) for i in raw_idx]
            if len(idx) != package.top_k_de:
                raise ValueError("each de_indices entry must have length top_k_de")
            if len(set(idx)) != len(idx) or min(idx) < 0 or max(idx) >= package.n_genes:
                raise ValueError("de_indices contains duplicate or out-of-range gene indices")
            if package.de_selection_method == "abs_delta":
                expected = [
                    int(i)
                    for i in select_de_genes(
                        ctrl_arr,
                        vec,
                        top_k=package.top_k_de,
                        method="abs_delta",
                        exclude_dropouts=package.de_exclude_dropouts,
                    ).tolist()
                ]
                if idx != expected:
                    raise ValueError("de_indices do not match declared abs_delta selection")
            serialized_de[pert] = idx
        else:
            computed = select_de_genes(
                ctrl_arr,
                vec,
                top_k=package.top_k_de,
                method="abs_delta",
                exclude_dropouts=package.de_exclude_dropouts,
            )
            serialized_de[pert] = [int(i) for i in computed.tolist()]

    assembled: dict[str, object] = {
        "schema_version": 1,
        "unit_id": package.unit_id,
        "grading_config_digest": resolved_config.digest,
        "gene_axis_digest": package.gene_axis_digest,
        "n_genes": package.n_genes,
        "top_k_de": package.top_k_de,
        "de_selection_method": package.de_selection_method,
        "de_exclude_dropouts": package.de_exclude_dropouts,
        "des_status": package.des_status,
        "perturbation_ids": list(package.evaluation_index),
        "ctrl_mean": [float(x) for x in ctrl_arr.tolist()],
        "train_mean": [float(x) for x in train_arr.tolist()],
        "true_profiles": serialized_true,
        "de_indices": serialized_de,
    }
    checked, _, _ = validate_protected_profile_bundle(
        assembled,
        package=package,
        config=resolved_config,
    )
    return checked


def render_profile_containerfile(
    *,
    base_image: str,
    unit_id: str,
    task_package_digest: str,
    evaluator_contract_digest: str,
    grader_bundle_digest: str,
    grading_config_digest: str,
    gene_axis_digest: str,
) -> str:
    """Render the OCI Containerfile for one protected profile evaluator image."""
    if _IMAGE_REFERENCE.fullmatch(base_image) is None:
        raise ValueError("base evaluator image must be pinned by sha256")
    return (
        f"FROM {base_image}\n"
        "ENV PYTHONDONTWRITEBYTECODE=1\n"
        "ENV PYTHONPATH=/opt/profile-pred\n"
        f'LABEL org.alphadiana.profile.unit-id="{unit_id}"\n'
        f'LABEL org.alphadiana.profile.task-package-digest="{task_package_digest}"\n'
        f'LABEL org.alphadiana.profile.evaluator-contract-digest="{evaluator_contract_digest}"\n'
        f'LABEL org.alphadiana.profile.grader-bundle-digest="{grader_bundle_digest}"\n'
        f'LABEL org.alphadiana.profile.grading-config-digest="{grading_config_digest}"\n'
        f'LABEL org.alphadiana.profile.gene-axis-digest="{gene_axis_digest}"\n'
        "COPY alphadiana /opt/profile-pred/alphadiana\n"
        "COPY evaluator-bundle.json /opt/profile-pred/evaluator-bundle.json\n"
        "COPY --chmod=0500 evaluate /opt/profile-pred/bin/evaluate\n"
        'ENTRYPOINT ["/opt/profile-pred/bin/evaluate"]\n'
    )


def build_profile_evaluator_image(
    *,
    package: ProfileTaskPackage,
    bundle: Mapping[str, object],
    base_image: str,
    image_name: str,
    output_root: Path,
    config: BioProfileGradingConfig | None = None,
    podman: str = "podman",
) -> ProfileEvaluatorBinding:
    """Build, inspect, and smoke-verify a digest-pinned profile evaluator image."""
    if _IMAGE_REFERENCE.fullmatch(base_image) is None:
        raise ValueError("base evaluator image must be pinned by sha256")
    if _IMAGE_NAME.fullmatch(image_name) is None or "@" in image_name:
        raise ValueError("evaluator image name is invalid")

    resolved_config = config if config is not None else load_packaged_profile_grading_config()
    checked_bundle, smoke_submission, expected = validate_protected_profile_bundle(
        bundle,
        package=package,
        config=resolved_config,
    )
    output_root = Path(output_root).expanduser().resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    context = Path(tempfile.mkdtemp(prefix=".profile-image-", dir=output_root))
    try:
        grader_bundle_digest = _stage_profile_grader(context)
        (context / "evaluator-bundle.json").write_text(
            json.dumps(checked_bundle, sort_keys=True, separators=(",", ":"), allow_nan=False),
            encoding="utf-8",
        )
        (context / "evaluate").write_text(
            "#!/usr/local/bin/python\n"
            "from alphadiana.scorer.bio.profile_entrypoint import main\n"
            "raise SystemExit(main())\n",
            encoding="utf-8",
        )
        (context / "Containerfile").write_text(
            render_profile_containerfile(
                base_image=base_image,
                unit_id=package.unit_id,
                task_package_digest=package.digest,
                evaluator_contract_digest=package.evaluator_contract_digest,
                grader_bundle_digest=grader_bundle_digest,
                grading_config_digest=resolved_config.digest,
                gene_axis_digest=package.gene_axis_digest,
            ),
            encoding="utf-8",
        )
        built = subprocess.run(
            [
                podman,
                "build",
                "--network=none",
                "--pull=false",
                "--file",
                str(context / "Containerfile"),
                "--tag",
                image_name,
                str(context),
            ],
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        if built.returncode != 0:
            raise RuntimeError("protected profile evaluator image build failed")

        inspected = subprocess.run(
            [podman, "image", "inspect", image_name],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if inspected.returncode != 0:
            raise RuntimeError("protected profile evaluator image inspect failed")
        inspected_item = json.loads(inspected.stdout)[0]
        digest = inspected_item["Digest"]
        labels = (inspected_item.get("Config") or {}).get("Labels") or {}
        expected_labels = {
            "org.alphadiana.profile.unit-id": package.unit_id,
            "org.alphadiana.profile.task-package-digest": package.digest,
            "org.alphadiana.profile.evaluator-contract-digest": package.evaluator_contract_digest,
            "org.alphadiana.profile.grader-bundle-digest": grader_bundle_digest,
            "org.alphadiana.profile.grading-config-digest": resolved_config.digest,
            "org.alphadiana.profile.gene-axis-digest": package.gene_axis_digest,
        }
        if not isinstance(labels, dict) or any(
            labels.get(key) != val for key, val in expected_labels.items()
        ):
            raise RuntimeError("protected profile evaluator image labels mismatch")

        binding = ProfileEvaluatorBinding(
            unit_id=package.unit_id,
            task_package_digest=package.digest,
            evaluator_contract_digest=package.evaluator_contract_digest,
            grading_config_digest=resolved_config.digest,
            gene_axis_digest=package.gene_axis_digest,
            image_reference=f"{image_name}@{digest}",
        )

        sandbox = PodmanEvaluationSandbox(
            binding.image_reference,
            entrypoint=resolved_config.sandbox.entrypoint,
            timeout_seconds=resolved_config.sandbox.timeout_seconds,
            max_input_bytes=resolved_config.sandbox.max_input_bytes,
            max_output_bytes=resolved_config.sandbox.max_output_bytes,
            memory=resolved_config.sandbox.memory,
            pids_limit=resolved_config.sandbox.pids_limit,
            executable=podman,
        )
        actual = run_profile_aggregate(sandbox, {"smoke": smoke_submission})
        if actual.aggregates["smoke"].to_wire() != expected["aggregates"]["smoke"]:
            raise RuntimeError("protected profile evaluator smoke test mismatch")
        return binding
    finally:
        shutil.rmtree(context, ignore_errors=True)


def _stage_profile_grader(context: Path) -> str:
    destination = context / "alphadiana" / "scorer" / "bio"
    destination.mkdir(parents=True)
    for package_dir in (context / "alphadiana", context / "alphadiana" / "scorer"):
        (package_dir / "__init__.py").write_text("", encoding="utf-8")
    for module in (profile_metrics, profile_models, profile_entrypoint):
        source = Path(module.__file__).resolve()
        (destination / source.name).write_bytes(source.read_bytes())
    (destination / "__init__.py").write_text("", encoding="utf-8")
    return _grader_bundle_digest(destination)


def _grader_bundle_digest(directory: Path) -> str:
    digest = hashlib.sha256()
    for module in (profile_metrics, profile_models, profile_entrypoint):
        source = directory / Path(module.__file__).name
        digest.update(source.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(source.read_bytes())
    return f"sha256:{digest.hexdigest()}"


def _finite_1d(value: object, expected_len: int, label: str) -> np.ndarray:
    if isinstance(value, (str, bytes, Mapping, bool)):
        raise TypeError(f"{label} must be a 1-D sequence of real numbers")
    try:
        if isinstance(value, np.ndarray):
            raw = value
        elif isinstance(value, Sequence):
            if len(value) != expected_len:
                raise ValueError(f"{label} must be a 1-D array of length {expected_len}")
            if any(isinstance(x, bool) for x in value):
                raise TypeError(f"{label} must contain real numbers")
            raw = np.asarray(value)
        elif isinstance(value, Iterable):
            items: list[object] = []
            for item in value:
                if len(items) == expected_len:
                    raise ValueError(f"{label} must be a 1-D array of length {expected_len}")
                if isinstance(item, bool):
                    raise TypeError(f"{label} must contain real numbers")
                items.append(item)
            raw = np.asarray(items)
        else:
            raise TypeError(f"{label} must be a 1-D sequence of real numbers")
    except ValueError as exc:
        if f"length {expected_len}" in str(exc):
            raise
        raise TypeError(f"{label} must be a 1-D sequence of real numbers") from exc

    if raw.dtype == np.bool_ or not (
        np.issubdtype(raw.dtype, np.integer) or np.issubdtype(raw.dtype, np.floating)
    ):
        raise TypeError(f"{label} must contain real numbers")
    if raw.ndim != 1 or raw.shape != (expected_len,):
        raise ValueError(f"{label} must be a 1-D array of length {expected_len}")
    try:
        arr = raw.astype(np.float64, copy=False)
    except OverflowError:
        raise ValueError(f"{label} contains non-finite values") from None
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{label} contains non-finite values")
    return arr


__all__ = [
    "build_profile_evaluator_image",
    "build_protected_profile_bundle",
    "canonical_profile_grader_bundle_digest",
    "render_profile_containerfile",
    "validate_protected_profile_bundle",
]
