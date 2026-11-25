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
