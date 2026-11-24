"""Provider protocols remain usable without an inference or simulator package."""

import subprocess
import sys

import pytest

from alphacore.environments.robotics.schemas import RobotTask
from alphadiana.data_preprocess.robotics.protocols import vlabench_contracts as vla
from alphadiana.data_preprocess.robotics.sources import source


def test_public_preparation_imports_no_inference_or_simulator():
    code = """
import sys
from alphadiana.data_preprocess.robotics import (
    prepare_calvin, prepare_libero, prepare_liberopro, prepare_robocasa,
    prepare_robodojo, prepare_vlabench,
)
for forbidden in ('alphaapollo', 'alphahebe', 'alphadiana.engine',
                  'alphadiana.harness', 'mujoco', 'torch', 'calvin_agent',
                  'robocasa', 'robosuite', 'VLABench'):
    assert not any(name == forbidden or name.startswith(forbidden + '.') for name in sys.modules), forbidden
"""
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_explicit_source_root_does_not_fall_back(monkeypatch, tmp_path):
    monkeypatch.setenv("ALPHACORE_ROBOTICS_SOURCES", str(tmp_path))
    assert source("vlabench") == tmp_path / "vlabench"
    monkeypatch.setenv("ALPHACORE_ROBOTICS_SOURCES", "relative")
    with pytest.raises(ValueError, match="absolute"):
        source("vlabench")


@pytest.mark.parametrize("field,value", [("task_index", 10), ("task_order_index", True), ("max_episode_steps", 301), ("track_sha256", "altered")])
def test_prepared_vlabench_protocol_rejects_invalid_catalog_identity(field, value):
    metadata = dict(suite=vla.TRACK, protocol=vla.PROTOCOL, action_format=vla.ACTION_FORMAT,
                    source_revision=vla.REVISION, task_order_index=0, task_index=0,
                    task_name="select_fruit", track_sha256="a" * 64, max_episode_steps=3)
    task = RobotTask("fruit:0", "vlabench", "select fruit", vla.ENVIRONMENT_VERSION, metadata)
    vla.validate_vlabench_task(task)
    metadata[field] = value
    changed = RobotTask("fruit:0", "vlabench", "select fruit", vla.ENVIRONMENT_VERSION, metadata)
    with pytest.raises(vla.VLABenchProtocolError):
        vla.validate_vlabench_task(changed)
