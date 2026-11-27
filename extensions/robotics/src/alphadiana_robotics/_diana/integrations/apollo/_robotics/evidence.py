"""Task protocol projection and verified Apollo native evidence readback."""

from __future__ import annotations

import re
from pathlib import Path

from alphadiana.scorer.native_episode import OFFICIAL_EXCLUSION_REASON

from ..robotics_worker import (
    APOLLO_DRIVERS,
    FAST_PROTOCOL,
    check_episode,
    check_robodojo_reset,
)
from . import facade_attr

_LIBERO_REQUIRED_FIELDS = (
    "benchmark",
    "suite",
    "task_index",
    "task_name",
    "seed",
    "episode_index",
    "horizon",
    "asset_sha256",
)
_BENCHMARK_BACKENDS = {
    "liberopro": "libero",
    "robocasa": "robocasa",
    "robodojo": "robodojo",
}
_ORIG_CHECK_EPISODE = check_episode
_ORIG_CHECK_ROBODOJO_RESET = check_robodojo_reset


def _expected_robocasa_episode(raw: dict) -> dict:
    from alphadiana.benchmarks.robotics.benchmark import robocasa_catalog

    if "source_revision" in raw and not isinstance(raw["source_revision"], str):
        raise ValueError("Invalid RoboCasa source_revision")
    revision, catalog = robocasa_catalog(raw.get("source_revision"))
    matches = [row for row in catalog if row["task_name"] == raw.get("task_name")]
    if len(matches) != 1 or matches[0]["suite"] != raw.get("suite"):
        raise ValueError("RoboCasa task differs from its prepared catalog")
    row = matches[0]
    for key in ("seed", "episode_index", "horizon"):
        if type(raw.get(key)) is not int or raw[key] < 0:
            raise ValueError(f"Invalid native task {key}")
    if raw["seed"] >= 2**32:
        raise ValueError("Invalid native task seed")
    count = raw.get("episode_count", 1)
    if raw["episode_index"] != 0 or type(count) is not int or count != 1:
        raise ValueError("Apollo RoboCasa evaluation requires one fresh rollout 0")
    start = raw.get("initial_state_start", 0)
    if type(start) is not int or start != 0:
        raise ValueError("RoboCasa has no selectable LIBERO initial_state_start")
    if "task_index" in raw and (
        type(raw["task_index"]) is not int or raw["task_index"] != row["task_index"]
    ):
        raise ValueError("RoboCasa task_index differs from its prepared catalog")
    extra = raw.get("extra_episode_steps", 0)
    if type(extra) is not int or extra < 0 or raw["horizon"] != row["horizon"] + extra:
        raise ValueError(
            "RoboCasa horizon differs from its native catalog plus extra steps"
        )
    if raw.get("split") not in ("pretrain", "target"):
        raise ValueError("Invalid RoboCasa scene split")
    from alphacore.environments.robotics.sources import VERSIONS

    return {
        "benchmark": "robocasa",
        "suite": row["suite"],
        "task_index": row["task_index"],
        "task_name": row["task_name"],
        "seed": raw["seed"],
        "episode_index": 0,
        "horizon": raw["horizon"],
        "extra_episode_steps": extra,
        "split": raw["split"],
        "source_revision": revision,
        "robosuite_revision": VERSIONS["robosuite"],
    }


def expected_episode(task) -> dict:
    """Project only execution protocol inputs, excluding evaluator answers."""
    raw = task.metadata.get("robotics")
    if isinstance(raw, dict) and raw.get("benchmark") == "robodojo":
        from alphadiana.benchmarks.robotics.robodojo import expected_robodojo_episode

        return expected_robodojo_episode(raw)
    if isinstance(raw, dict) and raw.get("benchmark") == "robocasa":
        return _expected_robocasa_episode(raw)
    if not isinstance(raw, dict) or raw.get("benchmark") != "liberopro":
        raise ValueError(
            "apollo_robotics requires a LIBERO-Pro or RoboCasa native task"
        )
    if not set(_LIBERO_REQUIRED_FIELDS).issubset(raw):
        raise ValueError("Incomplete native robot task protocol")
    expected = {key: raw[key] for key in _LIBERO_REQUIRED_FIELDS}
    expected["initial_state_start"] = raw.get("initial_state_start", 0)
    for key in ("task_index", "seed", "episode_index", "initial_state_start"):
        if type(expected[key]) is not int or expected[key] < 0:
            raise ValueError(f"Invalid native task {key}")
    if expected["initial_state_start"] + expected["episode_index"] >= 50:
        raise ValueError("Native task initial state is outside the published range")
    if type(expected["horizon"]) is not int or expected["horizon"] < 1:
        raise ValueError("Invalid native task horizon")
    for key in ("suite", "task_name"):
        if not isinstance(expected[key], str) or not expected[key]:
            raise ValueError(f"Invalid native task {key}")
    assets = expected["asset_sha256"]
    if not isinstance(assets, dict) or set(assets) != {"bddl", "init_states"}:
        raise ValueError("Native task requires its exact BDDL/initial-state assets")
    if any(
        not isinstance(v, str) or re.fullmatch(r"[0-9a-f]{64}", v) is None
        for v in assets.values()
    ):
        raise ValueError("Native task assets require SHA-256 digests")
    return expected


class EpisodeIdentityError(ValueError):
    """Evidence belongs to another case, driver or backend: a protocol error."""


class OfficialExclusionEvidence(ValueError):
    """A verified official RoboDojo exclusion, not a VALID scored outcome."""

    def __init__(self, readback, digest: str, native: dict):
        super().__init__("Official RoboDojo support-arm instability exclusion")
        self.readback, self.digest, self.native = readback, digest, native


def robodojo_boundary(readback) -> dict:
    """Return the RoboDojo boundary evidence mapping, or an empty dict."""
    evidence = getattr(readback, "evidence", None) or {}
    return ((evidence.get("execution") or {}).get("boundaries") or {}).get(
        "robodojo"
    ) or {}


def _official_exclusion(readback) -> dict | None:
    """The native outcome when it is a complete official instability exclusion."""
    native = robodojo_boundary(readback).get("native_outcome")
    projection = readback.projection
    if (
        isinstance(native, dict)
        and native.get("status") == OFFICIAL_EXCLUSION_REASON
        and native.get("native_unstable") is True
        and native.get("complete") is True
        and native.get("valid_for_success_rate") is False
        and native.get("metric_authority") == "vla-evaluation-harness"
        and getattr(projection, "terminal_reason", None) == OFFICIAL_EXCLUSION_REASON
    ):
        return native
    return None


_ORIG_EXPECTED_EPISODE = expected_episode


def verified_episode(
    task, root: Path, *, driver: str = "agent", on_official_reset=None
):
    """Read the planned identity and complete native evidence through Apollo.

    Raises ``EpisodeIdentityError`` when the evidence is for another case,
    driver or backend, and ``OfficialExclusionEvidence`` for a verified
    official exclusion; any other failure means no valid native outcome.
    """
    from alphaapollo.workflows.robotics import read_episode, read_robotics_episode_plan

    manifest, plan = read_robotics_episode_plan(root)
    resolve_expected = facade_attr(
        "expected_episode", expected_episode, _ORIG_EXPECTED_EPISODE
    )
    expected = resolve_expected(task)
    if (
        driver not in APOLLO_DRIVERS
        or manifest["method"].get("driver") != driver
        or manifest["backend"].get("type") != _BENCHMARK_BACKENDS[expected["benchmark"]]
    ):
        raise EpisodeIdentityError(
            "Apollo native evidence requires the selected driver and real robot backend"
        )
    if manifest["method"].get("memory") is not None:
        raise EpisodeIdentityError(
            "Apollo native evidence must be task-isolated without memory"
        )
    if len(plan["entries"]) != 1:
        raise EpisodeIdentityError(
            "Apollo execution must contain exactly one robot episode"
        )
    entry = plan["entries"][0]
    episode_check = facade_attr("check_episode", check_episode, _ORIG_CHECK_EPISODE)
    try:
        episode_check(expected, entry["episode"], driver)
    except ValueError as exc:
        raise EpisodeIdentityError(str(exc)) from exc
    readback = read_episode(
        root,
        entry,
        manifest_digest=plan["run_manifest_digest"],
        evaluator_identity=manifest["evaluator"]["identity"],
    )
    if readback.rejection is not None:
        raise ValueError(f"Apollo native evidence rejected: {readback.rejection}")
    if on_official_reset is not None:
        # An official exclusion still consumes the scene selected by its reset.
        on_official_reset(readback.evidence)
    native = _official_exclusion(readback)
    if native is not None:
        raise OfficialExclusionEvidence(readback, plan["run_manifest_digest"], native)
    projection = readback.projection
    if (
        projection is None
        or projection.validity != "VALID"
        or projection.error
        or type(projection.correct) is not bool
    ):
        raise ValueError("Apollo episode did not produce a valid native outcome")
    if expected.get("protocol") == FAST_PROTOCOL:
        reset_check = facade_attr(
            "check_robodojo_reset", check_robodojo_reset, _ORIG_CHECK_ROBODOJO_RESET
        )
        reset_check(expected, readback.evidence)
    return readback, plan["run_manifest_digest"]
