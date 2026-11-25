"""Freeze real files and detect changes without any simulator/GPT-as-Policy import."""

import copy

import pytest

from alphadiana.data_preprocess.robotics.protocols import robodojo_panel as runtime


@pytest.fixture
def native(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "git_output", lambda *args: runtime.ROBODOJO_REVISION)
    layouts = tmp_path / "Assets/Eval_Layout/RoboDojo/arx_x5/0"
    layouts.mkdir(parents=True)
    for case in runtime.case_specs(0):
        # Native selection is a sorted index, not the numeric suffix itself.
        (layouts / f"{case['runtime_task']}_{case['layout_id'] + 10}.json").write_text("{}")
    for task, count, group in (("imitate_sorting_sequence", 6, "0"), ("make_kong", 4, "")):
        folder = tmp_path / "Assets/Traj/RoboDojo" / task / group
        folder.mkdir(parents=True)
        for i in range(count):
            (folder / f"{i}.pkl").write_bytes(b"opaque: must not deserialize")
    source = tmp_path / "task/RoboDojo/tasks"
    source.mkdir(parents=True)
    (source / "build_tower.py").write_text("# source identity\n")
    return tmp_path


def test_freeze_and_verify_all_layout_and_support_assets(native):
    panel = runtime.native_panel(native_checkout=native, eval_seed=0)
    assert len(panel["cases"]) == 60
    assert panel["cases"][0]["layout"]["path"].endswith("_10.json")
    assert runtime.native_panel(native_checkout=native, eval_seed=0, panel=panel) == panel


@pytest.mark.parametrize(
    "path",
    [
        "Assets/Eval_Layout/RoboDojo/arx_x5/0/build_tower_10.json",
        "Assets/Traj/RoboDojo/imitate_sorting_sequence/0/0.pkl",
        "task/RoboDojo/tasks/build_tower.py",
    ],
)
def test_changed_source_or_asset_rejected(native, path):
    panel = runtime.native_panel(native_checkout=native, eval_seed=0)
    (native / path).write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        runtime.native_panel(native_checkout=native, eval_seed=0, panel=panel)


def test_forged_hash_and_legacy_manifest_rejected(native):
    panel = runtime.native_panel(native_checkout=native, eval_seed=0)
    altered = copy.deepcopy(panel)
    altered["panel_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="changed"):
        runtime.native_panel(native_checkout=native, eval_seed=0, panel=altered)
    with pytest.raises(ValueError, match="Regenerate"):
        runtime.native_panel(native_checkout=native, eval_seed=0, panel={"panel_id": "old"})
