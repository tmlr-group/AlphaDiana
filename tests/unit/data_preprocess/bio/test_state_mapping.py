"""Public mapping identities remain pinned independently of model execution."""

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from alphadiana.data_preprocess.bio import state_mapping

RECIPE_ROOT = Path(state_mapping.__file__).parent / "state_models"
MAPPING_ROOT = Path(state_mapping.__file__).parent / "public_mappings"


@pytest.mark.parametrize(
    "binding_path", sorted(RECIPE_ROOT.glob("state-*.yaml")), ids=lambda p: p.stem
)
def test_packaged_public_mapping_resolves_and_matches_axes(binding_path):
    spec = SimpleNamespace(**yaml.safe_load(binding_path.read_text())["model_spec"])
    mapping = state_mapping.load_state_public_mapping(spec)
    assert mapping.model_id == spec.id
    assert mapping.source.revision == "d790193bb2c93726541a75ca3fa873a92ed44da5"
    assert mapping.source.immutable_url.endswith(mapping.source.revision)
    assert mapping.split_membership[spec.cell_context].test
    assert mapping.perturbation_axis
    assert mapping.gene_axis


def test_public_mapping_refuses_modified_bytes_and_axis_identity(tmp_path):
    spec = SimpleNamespace(
        **yaml.safe_load((RECIPE_ROOT / "state-fewshot-k562.yaml").read_text())[
            "model_spec"
        ]
    )
    name = f"sha256-{spec.public_mapping_digest}.json"
    target = tmp_path / name
    shutil.copyfile(MAPPING_ROOT / name, target)
    payload = json.loads(target.read_text())
    payload["source"]["repository"] = "modified/repository"
    target.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="public mapping digest mismatch"):
        state_mapping.load_state_public_mapping(spec, mapping_root=tmp_path)
    spec.gene_axis_digest = "0" * 64
    with pytest.raises(ValueError, match="gene axis digest mismatch"):
        state_mapping.load_state_public_mapping(spec)


def test_public_mapping_refuses_symlinks(tmp_path):
    spec = SimpleNamespace(
        **yaml.safe_load((RECIPE_ROOT / "state-fewshot-k562.yaml").read_text())[
            "model_spec"
        ]
    )
    name = f"sha256-{spec.public_mapping_digest}.json"
    (tmp_path / name).symlink_to(MAPPING_ROOT / name)
    with pytest.raises(FileNotFoundError, match="missing or a symlink"):
        state_mapping.load_state_public_mapping(spec, mapping_root=tmp_path)


PINS_PATH = (
    Path(state_mapping.__file__).parent / "state_release_pins" / "state-release-pins.json"
)


@pytest.mark.parametrize(
    "binding_path", sorted(RECIPE_ROOT.glob("state-*.yaml")), ids=lambda p: p.stem
)
def test_every_packaged_binding_has_release_pins_for_its_checkpoint(binding_path):
    spec = SimpleNamespace(**yaml.safe_load(binding_path.read_text())["model_spec"])
    release = state_mapping.load_state_release_pins(spec)
    assert (release.model_id, release.checkpoint_sha256) == (
        spec.id,
        spec.checkpoint_sha256,
    )
    assert release.repository == "arcinstitute/ST-HVG-Replogle"
    assert release.revision == "bb6a9562cbbf1fd152df14cc53b4cc7517c77175"
    assert release.adata_pred_sha256 != release.adata_real_sha256


def test_release_pins_require_model_and_checkpoint_and_a_strict_schema(tmp_path):
    spec = SimpleNamespace(
        **yaml.safe_load((RECIPE_ROOT / "state-fewshot-k562.yaml").read_text())[
            "model_spec"
        ]
    )
    other = SimpleNamespace(
        **yaml.safe_load((RECIPE_ROOT / "state-zeroshot-k562.yaml").read_text())[
            "model_spec"
        ]
    )
    for unpinned in (
        SimpleNamespace(id=spec.id, checkpoint_sha256="0" * 64),
        SimpleNamespace(id=spec.id, checkpoint_sha256=other.checkpoint_sha256),
        SimpleNamespace(id="state-fewshot-unknown", checkpoint_sha256=spec.checkpoint_sha256),
    ):
        with pytest.raises(ValueError, match="no reviewed STATE release pins"):
            state_mapping.load_state_release_pins(unpinned)

    payload = json.loads(PINS_PATH.read_text())
    payload["releases"][0]["var_dims_sha256"] = "0" * 64
    extra = tmp_path / "extra.json"
    extra.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="invalid STATE release pins"):
        state_mapping.load_state_release_pins(spec, pins_path=extra)

    payload = json.loads(PINS_PATH.read_text())
    payload["releases"].append(dict(payload["releases"][0]))
    duplicate = tmp_path / "duplicate.json"
    duplicate.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="unique checkpoints"):
        state_mapping.load_state_release_pins(spec, pins_path=duplicate)

    link = tmp_path / "link.json"
    link.symlink_to(PINS_PATH)
    with pytest.raises(FileNotFoundError, match="missing or a symlink"):
        state_mapping.load_state_release_pins(spec, pins_path=link)
