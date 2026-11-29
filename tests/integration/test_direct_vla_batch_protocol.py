"""Paired producer/consumer regressions for RoboCasa Direct VLA protocol fields.

The producer is Apollo's real ``_execute`` (Apollo #669's
``_verified_protocol_fields`` projection) over a constructed official
RoboCasa environment and served model; the consumer is Diana's strict
``validate_episode_result``. No GPU is used.
"""

import ast
import asyncio
import json
import socket
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("vla_eval")

import alphaapollo
from alphadiana.data_preprocess.robotics.prepare_robocasa import (
    ENVIRONMENT_VERSION,
    ROBOCASA_REVISION,
    SNAPSHOT_PATH,
    prepare,
)
from alphadiana.harness.base import AgentResponse
from alphadiana.scorer.native_episode import validate_episode_result

_APOLLO_ROOT = Path(alphaapollo.__file__).resolve().parents[1]
_OPENPI_CLIENT = (
    _APOLLO_ROOT / "third_party" / "openpi" / "packages" / "openpi-client" / "src"
)
if _OPENPI_CLIENT.is_dir():
    sys.path.insert(0, str(_OPENPI_CLIENT))
pytest.importorskip("openpi_client")

import anyio  # noqa: E402

_RECIPE = """\
defaults:
  - robotics/evaluation
  - robotics/deployment/openpi@deployment: robocasa365_external
  - robotics/environment@environment: robocasa
  - override /robotics/profiles@evaluation_profile: robocasa/robocasa365_v1
  - _self_
dataset:
  path: ${oc.env:ALPHAAPOLLO_ROBOCASA_DATASET}/public/test.parquet
  format: parquet
  split: test
  input_key: statement
  id_key: task_uid
  metadata_keys: [domain, group_id]
  task_payload_path: ${oc.env:ALPHAAPOLLO_ROBOCASA_DATASET}/private/test.parquet
  task_payload_key: env_payload
  task_payload_envelope: robot_task
environment:
  options:
    artifact_root: ${oc.env:ALPHAAPOLLO_ROBOTICS_ARTIFACT_ROOT}
evaluation_profile:
  profile_id: robocasa-direct-batch-protocol
  authority_revision: direct-batch-protocol-v1
  suites:
    - {name: atomic_seen, task_count: 18, policy_horizon: __ATOMIC__, formal_score: false}
    - {name: composite_seen, task_count: 16, policy_horizon: __COMPOSITE__, formal_score: false}
    - {name: composite_unseen, task_count: 16, policy_horizon: __COMPOSITE__, formal_score: false}
runtimes: {}
driver:
  type: direct
  options: {}
execution:
  engine: harness
  scope: diagnostic
  run_id: direct-vla-batch-protocol
  concurrency: 1
  resume: false
  harness_endpoint: ws://127.0.0.1:${oc.env:ALPHAAPOLLO_DIRECT_BATCH_PORT}
  coverage:
    suites: [atomic_seen]
    tasks: __TASK__
    rollouts: [__ROLLOUTS__]
output:
  directory: ${oc.env:ALPHAAPOLLO_ROBOTICS_RUN_DIR}
  format: jsonl
"""


def _free_port() -> int:
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


def _pinned_construction(module_path: str, class_names: set[str]) -> dict:
    """Reuse Apollo's pinned constructed RoboCasa classes without importing its test package."""
    source = ast.parse((_APOLLO_ROOT / module_path).read_text(encoding="utf-8"))
    namespace = {"np": np, "SimpleNamespace": SimpleNamespace, "threading": threading}
    for node in source.body:
        if isinstance(node, ast.ClassDef) and node.name in class_names:
            exec(compile(ast.Module([node], []), module_path, "exec"), namespace)
    missing = class_names - set(namespace)
    assert not missing, f"pinned construction lost {missing}"
    return namespace


@pytest.fixture(scope="module")
def constructed_environment():
    harness = _pinned_construction(
        "tests/unit/common/execution/robotics/test_robocasa_harness.py", {"Wrapper"}
    )
    mobile = _pinned_construction(
        "tests/unit/common/execution/robotics/test_robocasa_direct_pose.py",
        {"_Arm", "_Composite", "_MobileEnvironment"},
    )
    Wrapper, MobileEnvironment = harness["Wrapper"], mobile["_MobileEnvironment"]

    class Gym(Wrapper):
        def __init__(self):
            super().__init__()
            self.unwrapped.env = MobileEnvironment()
            self.unwrapped.env._check_success = self.oracle

        def observation(self):
            observation = super().observation()
            for key in observation:
                if key.startswith("video."):
                    observation[key] = np.zeros((256, 256, 3), dtype=np.uint8)
            observation["annotation.human.task_description"] = (
                f"sample {len(self.seeds)}"
            )
            return observation

    return Gym


def _diana_episode(spec) -> dict:
    """Project the planned episode the way Diana's benchmark metadata does."""

    metadata = spec.task.backend_metadata
    episode = {
        "benchmark": "robocasa",
        "suite": spec.suite,
        "task_name": metadata["task_name"],
        "task_index": spec.task_index,
        "seed": spec.reset_seed,
        "horizon": spec.policy_horizon,
        "episode_index": spec.rollout_index,
        "split": metadata["split"],
    }
    if metadata.get("extra_episode_steps"):
        episode["extra_episode_steps"] = metadata["extra_episode_steps"]
    return episode


def _prepare_batch(
    tmp_path,
    monkeypatch,
    constructed_environment,
    *,
    extra_episode_steps,
    explicit_revision,
):
    from alphaapollo.domains.robotics import execution
    from alphaapollo.domains.robotics.policy.serving.predict import PredictPolicy
    from alphaapollo.domains.robotics.runtime.backends.robocasa import (
        RoboCasaBackend,
        protocol,
    )
    from alphaapollo.workflows.config import compose_config_mapping
    from alphaapollo.workflows.setup.robotics import backends
    from alphaapollo.workflows.setup.robotics.config import parse_robotics_run_config

    dataset = prepare(
        environment_version=ENVIRONMENT_VERSION,
        suite="atomic_seen",
        source_revision=ROBOCASA_REVISION,
        scene_split="target",
        extra_episode_steps=extra_episode_steps,
        output_root=tmp_path / "prepared",
        splits=("test",),
    )
    port = _free_port()
    for name, value in {
        "ALPHAAPOLLO_ROBOCASA_DATASET": str(dataset.root),
        "ALPHAAPOLLO_ROBOCASA_CKPT_IDENTITY": "constructed-policy",
        "ALPHAAPOLLO_ROBOTICS_ARTIFACT_ROOT": str(tmp_path / "artifacts"),
        "ALPHAAPOLLO_ROBOTICS_RUN_DIR": str(tmp_path / "run"),
        "ALPHAAPOLLO_DIRECT_BATCH_PORT": str(port),
    }.items():
        monkeypatch.setenv(name, value)
    catalog = list(map(json.loads, SNAPSHOT_PATH.read_text().splitlines()))
    monkeypatch.setattr(
        protocol.upstream,
        "_task_registry",
        lambda: {
            suite: [row["task_name"] for row in catalog if row["suite"] == suite]
            for suite in ("atomic_seen", "composite_seen", "composite_unseen")
        },
    )
    horizons = {row["task_name"]: row["horizon"] for row in catalog}
    monkeypatch.setattr(protocol.upstream, "_task_horizon", horizons.__getitem__)

    def make_env(_benchmark, _name):
        return constructed_environment()

    monkeypatch.setattr(protocol.Benchmark, "_make_env", make_env)
    monkeypatch.setattr(
        backends,
        "_robocasa_robot_backend",
        lambda _config, **options: RoboCasaBackend(
            factory=protocol.Benchmark, **options
        ),
    )

    class Policy:
        def __init__(self, *, expected, **_kwargs):
            self.provenance = {
                "expected": dict(expected),
                "client": "constructed-policy",
                "server_reported": {
                    "alphaapollo": {
                        **expected,
                        "schema_version": 1,
                        "checkpoint_identity_verified": False,
                        "harness_service_id": "robocasa-test",
                    }
                },
            }

        def infer(self, _inputs):
            raise AssertionError("native inference uses the served model")

        def close(self):
            pass

    import alphaapollo.domains.robotics.policy as vla

    monkeypatch.setattr(vla, "OpenPIClientPolicy", Policy)

    recipe_text = (
        _RECIPE.replace("__ATOMIC__", str(1050 + extra_episode_steps))
        .replace("__COMPOSITE__", str(4350 + extra_episode_steps))
        .replace("__ROLLOUTS__", "0")
        .replace("__TASK__", "all")
    )
    scout = tmp_path / "scout.yaml"
    scout.write_text(recipe_text)
    scout_config = parse_robotics_run_config(compose_config_mapping(scout))
    from alphaapollo.workflows.data import load_prepared_inputs
    from alphaapollo.workflows.robotics import build_robotics_episode_plan

    scouts = build_robotics_episode_plan(
        scout_config,
        load_prepared_inputs(scout_config),
        driver_identity="pending-run-manifest",
    )
    recipe = tmp_path / "recipe.yaml"
    recipe.write_text(
        recipe_text.replace("tasks: all", f'tasks: ["{scouts[0].task_uid}"]')
    )
    requested_config = parse_robotics_run_config(compose_config_mapping(recipe))
    specs = build_robotics_episode_plan(
        requested_config,
        load_prepared_inputs(requested_config),
        driver_identity="pending-run-manifest",
    )
    episodes = []
    for spec in specs:
        episode = _diana_episode(spec)
        if explicit_revision:
            episode["source_revision"] = ROBOCASA_REVISION
        episodes.append(episode)

    class Model(PredictPolicy):
        def predict(self, observation, _session):
            assert observation["observation/state"].shape == (16,)
            return {"actions": np.zeros((50, 12), dtype=np.float32)}

    request = {
        "config_path": str(recipe),
        "concurrency": 1,
        "episodes": [
            {"task_id": f"diana-task-{index}", "episode": episode}
            for index, episode in enumerate(episodes)
        ],
    }

    async def drive():
        from vla_eval.model_servers.serve import serve_async

        from alphaapollo.domains.robotics.policy.serving.harness import (
            HarnessPolicyServer,
        )

        server = HarnessPolicyServer(Model(), service_id="robocasa-test")
        async with anyio.create_task_group() as group:
            await group.start(serve_async, server, "127.0.0.1", port)
            try:
                batch = await asyncio.to_thread(
                    execution._execute, request, tmp_path / "batch"
                )
            except execution.DirectVLABatchError as error:
                batch = error
            group.cancel_scope.cancel()
        return batch

    return asyncio.run(drive()), episodes


@pytest.mark.parametrize(
    ("extra_episode_steps", "explicit_revision"),
    [(0, True), (1000, False)],
    ids=["explicit-source-revision", "extended-horizon"],
)
def test_batch_produces_protocol_fields_diana_scores(
    tmp_path,
    monkeypatch,
    constructed_environment,
    extra_episode_steps,
    explicit_revision,
):
    """Apollo #669's projection and Diana's validator agree on each option."""

    batch, episodes = _prepare_batch(
        tmp_path,
        monkeypatch,
        constructed_environment,
        extra_episode_steps=extra_episode_steps,
        explicit_revision=explicit_revision,
    )
    assert not isinstance(batch, Exception)
    assert batch["completed"] is True
    episode = episodes[0]
    result = batch["episodes"]["diana-task-0"]
    if explicit_revision:
        assert result["source_revision"] == ROBOCASA_REVISION
    else:
        assert "source_revision" not in result
    assert result["extra_episode_steps"] == extra_episode_steps
    # The consumer side stays strict: this exact successful native evidence
    # must pass Diana's validator bound to its requested protocol fields.
    task = SimpleNamespace(metadata={"robotics": episode})
    response = AgentResponse(
        answer=result["success"],
        response_json=result,
        finish_reason=result["stop_reason"],
    )
    verified = validate_episode_result(task, response)
    assert verified is result
    assert verified["completed"] is True and verified["success"] is True
