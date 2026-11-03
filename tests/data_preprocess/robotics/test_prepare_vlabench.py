"""Track preparation is a literal-data operation, independent of MuJoCo."""

import json

import pytest

from alphadiana.data_preprocess.robotics.protocols.vlabench_contracts import TRACK
from alphadiana.data_preprocess.robotics.protocols.vlabench_track import read_track
from alphadiana.data_preprocess.robotics import prepare_vlabench


def track_source(tmp_path):
    configs = tmp_path / "VLABench/configs"
    tracks = configs / "evaluation/tracks"
    tracks.mkdir(parents=True)
    names = [f"select_{index}" for index in range(10)]
    track = {
        name: [{"task": {"instructions": f"episode {index}"}} for index in range(50)]
        for name in names
    }
    (tracks / f"{TRACK}.json").write_text(json.dumps(track))
    (configs / "__init__.py").write_text(f"name2config = {{'series': {names!r}}}\n")
    (configs / "task_config.json").write_text(
        json.dumps({"series": {"evaluation": {"max_episode_length": 250}}})
    )
    return tmp_path


def test_preparation_preserves_all_fifty_config_ordinals(tmp_path, monkeypatch):
    root = track_source(tmp_path / "source")
    monkeypatch.setattr(prepare_vlabench, "verify_checkout", lambda path: None)
    result = prepare_vlabench.prepare(
        source_root=root, output_root=tmp_path / "data", output_format="jsonl"
    )
    rows = [
        json.loads(line) for line in (result.root / "private/test.jsonl").read_text().splitlines()
    ]
    assert len(rows) == 500
    first, last = json.loads(rows[0]["env_payload"]), json.loads(rows[-1]["env_payload"])
    assert first["task_index"] == first["initial_state_index"] == 0
    assert last["task_index"] == 9 and last["initial_state_index"] == 49
    assert first["max_episode_steps"] == 250
    assert len(first["track_sha256"]) == 64
    assert "episode_config" not in first


def test_registry_is_never_executed(tmp_path):
    root = track_source(tmp_path)
    (root / "VLABench/configs/__init__.py").write_text(
        "name2config = __import__('os').system('exit 99')"
    )
    with pytest.raises(ValueError):
        read_track(root)


def test_track_rejects_incomplete_episode_coverage(tmp_path):
    root = track_source(tmp_path)
    path = root / f"VLABench/configs/evaluation/tracks/{TRACK}.json"
    track = json.loads(path.read_text())
    track["select_0"].pop()
    path.write_text(json.dumps(track))
    with pytest.raises(RuntimeError, match="fifty"):
        read_track(root)
