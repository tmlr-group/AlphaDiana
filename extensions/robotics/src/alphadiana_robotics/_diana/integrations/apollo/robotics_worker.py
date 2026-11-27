"""Execute one manifest-bound Apollo robot episode in an owned child process."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from alphadiana.data_preprocess.robotics.protocols import (
    robodojo_fast5x50,
    robodojo_fast10,
)
from alphadiana.integrations.apollo.robotics_gate import AGENT_EPISODE_CLOCK_S

# Apollo drivers the Diana adapters dispatch. Every registered apollo_* agent and
# scorer must name one of them (checked by tests).
APOLLO_DRIVERS = frozenset({"agent", "direct", "replay"})


FAST_PROTOCOL = robodojo_fast10.PROTOCOL
OFFICIAL_LOOP_PROTOCOL = robodojo_fast5x50.PROTOCOL

# Decoding is part of each protocol; Panel60 keeps its diagnostic values.
_PANEL_DECODING = {"prediction_horizon": 50, "replan_steps": 10}
_DECODING = {
    module.PROTOCOL: {
        "prediction_horizon": module.PREDICTION_HORIZON,
        "replan_steps": module.REPLAN_STEPS,
    }
    for module in (robodojo_fast10, robodojo_fast5x50)
}

# The Fast subset's per-episode wall clock (eval_setting.md), started by Apollo
# before environment initialization.
FAST_EPISODE_TIMEOUT_S = AGENT_EPISODE_CLOCK_S


def _check_robodojo_episode(expected: dict, episode: dict, driver: str) -> None:
    if expected["protocol"] == robodojo_fast5x50.PROTOCOL and driver != "direct":
        raise ValueError("The Fast official-loop diagnostic is a Direct VLA check only")
    case = expected["case"]
    wanted = {
        "suite": "robodojo",
        "task_index": expected["task_index"],
        # The Profile names the published evaluation group. The worker's
        # reset seed is separately bound by the complete native case below.
        "reset_seed": case["eval_seed"],
        "initial_state_index": case["layout_id"],
        "rollout_index": case["rollout_index"],
        "policy_horizon": expected["horizon"],
        "settling_steps": 0,
        **_DECODING.get(expected["protocol"], _PANEL_DECODING),
        "simulator_seed_scope": "episode",
    }
    for key, value in wanted.items():
        if type(episode.get(key)) is not type(value) or episode[key] != value:
            raise ValueError(f"Apollo episode {key} differs from the Diana task")
    task = episode["task"]
    if (
        task.get("benchmark") != "robodojo"
        or task.get("environment_version") != expected["environment_version"]
    ):
        raise ValueError("Apollo RoboDojo task environment differs from the Diana task")
    metadata = task["backend_metadata"]
    for key in (
        "suite",
        "task_index",
        "task_name",
        "native_task",
        "source_revision",
        "protocol",
        "panel_sha256",
        "case",
    ):
        actual, value = metadata.get(key), expected[key]
        if type(actual) is not type(value) or json.dumps(
            actual, sort_keys=True, allow_nan=False
        ) != json.dumps(value, sort_keys=True, allow_nan=False):
            raise ValueError(f"Apollo episode {key} differs from the Diana task")
    for key, value in {
        "extra_episode_steps": expected["extra_episode_steps"],
        "max_episode_steps": expected["horizon"],
    }.items():
        actual = metadata.get(key, 0 if key == "extra_episode_steps" else None)
        if type(actual) is not type(value) or actual != value:
            raise ValueError(f"Apollo episode {key} differs from the Diana task")
    if expected["protocol"] in _DECODING:
        # An agent always runs under the Fast clock; a Direct harness stream or a
        # model-free replay (diagnostic, no model time) may leave it to the native
        # step limit, but never sets another value.
        untimed = driver in {"direct", "replay"}
        allowed = (FAST_EPISODE_TIMEOUT_S,) + ((None,) if untimed else ())
        if episode.get("episode_timeout_s") not in allowed:
            raise ValueError(
                f"Apollo episode episode_timeout_s must be {FAST_EPISODE_TIMEOUT_S} s "
                "for the Fast subset"
            )


def check_robodojo_reset(expected: dict, evidence: dict) -> None:
    """Bind the layout the native worker actually reset to the Fast case."""
    if expected.get("protocol") != FAST_PROTOCOL:
        return
    case = expected["case"]
    try:
        selected = evidence["reset"]["info"]["native_reset"]["metadata"]
        identity = dict(selected["evaluation_case"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Apollo evidence lacks the native reset layout") from exc
    for key, actual in (
        ("eval_seed", selected.get("eval_seed")),
        ("layout_id", selected.get("layout_id")),
        ("case_id", identity.get("case_id")),
        ("layout_id", identity.get("layout_id")),
    ):
        if type(actual) is not type(case[key]) or actual != case[key]:
            raise ValueError(f"Native reset {key} differs from the Fast case")


def check_episode(expected: dict, episode: dict, driver: str = "agent") -> None:
    """Reject a differently paired episode before starting any live resources."""
    benchmark = expected.get("benchmark")
    if benchmark == "robodojo":
        _check_robodojo_episode(expected, episode, driver)
        return
    if benchmark not in {"liberopro", "robocasa"}:
        raise ValueError("Apollo robotics adapter supports liberopro and robocasa")
    index = (
        expected["initial_state_start"] + expected["episode_index"]
        if benchmark == "liberopro"
        else 0
    )
    wanted = {
        "suite": expected["suite"],
        "task_index": expected["task_index"],
        "reset_seed": expected["seed"],
        "initial_state_index": index,
        "rollout_index": index,
        "policy_horizon": expected["horizon"],
        "settling_steps": 10 if benchmark == "liberopro" else 0,
        "prediction_horizon": 10 if benchmark == "liberopro" else 50,
        "replan_steps": 5,
    }
    for key, value in wanted.items():
        if type(episode.get(key)) is not type(value) or episode.get(key) != value:
            raise ValueError(f"Apollo episode {key} differs from the Diana task")
    task = episode["task"]
    if task["benchmark"] != expected["benchmark"]:
        raise ValueError("Apollo episode benchmark differs from the Diana task")
    metadata = task["backend_metadata"]
    if metadata["task_name"] != expected["task_name"]:
        raise ValueError("Apollo episode task_name differs from the Diana task")
    if benchmark == "liberopro":
        for name in ("bddl", "init_states"):
            if metadata.get(f"asset_{name}_sha256") != expected["asset_sha256"][name]:
                raise ValueError(
                    f"Apollo episode {name} asset differs from the Diana task"
                )
    else:
        for key, value in {
            "suite": expected["suite"],
            "task_index": expected["task_index"],
            "action_format": "robocasa365_12d",
            "protocol": "openpi",
            "split": expected["split"],
            "source_revision": expected["source_revision"],
            "robosuite_revision": expected["robosuite_revision"],
            "max_episode_steps": expected["horizon"],
            "extra_episode_steps": expected["extra_episode_steps"],
        }.items():
            actual = metadata.get(key, 0 if key == "extra_episode_steps" else None)
            if type(actual) is not type(value) or actual != value:
                raise ValueError(f"Apollo episode {key} differs from the Diana task")
        environment_version = f"robocasa-{expected['source_revision']}+robosuite-{expected['robosuite_revision']}"
        if task.get("environment_version") != environment_version:
            raise ValueError(
                "Apollo episode environment_version differs from the Diana task"
            )
        if episode.get("simulator_seed_scope") != "task_environment":
            raise ValueError("Apollo RoboCasa requires task_environment seeding")


def slot_overrides(slot: dict | None) -> list[str]:
    """A slot moves only the worker port; no scientific input changes."""
    if slot is None:
        return []
    port = slot["worker_port"]
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Invalid slot worker port")
    return [f"environment.options.backend.options.port={port}"]


def _policy_lifecycle(config) -> str | None:
    if config.deployment is None:
        return None
    return dict(config.deployment.options or {}).get("lifecycle", "managed")


def _vla_free(config) -> bool:
    """Apollo's RoboDojo test for an agent with no VLA: no policy service runs."""
    return (
        config.deployment is None
        and config.driver is not None
        and config.driver.type == "agent"
        and config.policy is None
    )


def _backend(config) -> tuple[str | None, dict]:
    # Apollo keeps the nested backend resource as a frozen JSON mapping.
    backend = config.environment.options.get("backend") or {}
    return backend.get("type"), dict(backend.get("options") or {})


def _uses_rdsim_launcher(options: dict) -> bool:
    """Apollo's own test for rd-sim mode; only that launcher reads ROBODOJO_GPU."""
    from alphaapollo.domains.robotics.runtime.backends.robodojo.rdsim_hostenv import (
        uses_launcher,
    )

    command = options.get("worker_command")
    return bool(command) and uses_launcher(command)


def _check_slot(config, slot: dict, concurrent: bool) -> None:
    kind, options = _backend(config)
    if kind != "robodojo":
        raise ValueError("GPU slots apply only to the RoboDojo backend")
    if not _uses_rdsim_launcher(options):
        raise ValueError(
            "GPU slots require worker_command to start rdsim_launch.py; "
            "otherwise ROBODOJO_GPU is ignored and every simulator shares one GPU"
        )
    if options.get("port") != slot["worker_port"]:
        raise ValueError("Apollo did not bind the slot's worker port")
    # Concurrent episodes must not start one VLA server each on a GPU: they
    # share the external service, or the agent has no VLA at all.
    if concurrent and _policy_lifecycle(config) != "external" and not _vla_free(config):
        raise ValueError(
            "Concurrent RoboDojo episodes require the shared external VLA service "
            "or an agent with no VLA (no deployment and no policy)"
        )


def execute(request: dict) -> None:
    # Optional provider imports belong to execution, never Diana's base import.
    from alphaapollo.workflows.data import load_prepared_inputs
    from alphaapollo.workflows.robotics import (
        build_robotics_episode_plan,
        load_configured_robotics,
        read_robotics_episode_plan,
        run_robotics_evaluation,
    )

    try:
        config, inputs = _admit(request, load_configured_robotics, load_prepared_inputs)
        if not callable(read_robotics_episode_plan):
            raise ValueError("Apollo provider lacks the verified robotics readback API")
        episodes = build_robotics_episode_plan(
            config, inputs, driver_identity="preflight"
        )
        if len(episodes) != 1:
            raise ValueError(
                "Apollo robotics adapter requires exactly one planned episode"
            )
        check_episode(
            request["expected"], episodes[0].to_dict(), request.get("driver", "agent")
        )
    except ValueError as exc:
        # A wrong case, recipe or slot binding is a protocol error: Diana
        # stops the run instead of counting an infra-invalid episode.
        refused = Path(request["output_root"]).parent / "protocol_error.json"
        try:
            refused.write_text(json.dumps({"error": str(exc)}), encoding="utf-8")
        except OSError:
            pass  # the raised error still stops this episode
        raise
    run_robotics_evaluation(
        config, inputs=inputs, workdir=Path(request["output_root"]), resume=False
    )


def _composed_digest(mapping: dict) -> str:
    return hashlib.sha256(
        json.dumps(mapping, sort_keys=True, default=str).encode()
    ).hexdigest()


def _admit(request: dict, load_configured_robotics, load_prepared_inputs):
    path = Path(request["config_path"])
    if hashlib.sha256(path.read_bytes()).hexdigest() != request["config_sha256"]:
        raise ValueError("Apollo configuration changed after Diana dispatch")
    slot = request.get("slot")
    official = request.get("expected", {}).get("protocol") == OFFICIAL_LOOP_PROTOCOL
    if "composed_sha256" in request or official:
        from alphaapollo.workflows.config import compose_config_mapping
        from alphaapollo.workflows.robotics import parse_robotics_run_config

        mapping = compose_config_mapping(path)
        if (
            "composed_sha256" in request
            and _composed_digest(mapping) != request["composed_sha256"]
        ):
            raise ValueError("Resolved Apollo recipe changed after the reporting gate")
        if slot is not None:
            mapping["environment"]["options"]["backend"]["options"]["port"] = slot[
                "worker_port"
            ]
        if official:
            from alphadiana.integrations.apollo.robodojo_layouts import (
                apply_official_cursor,
            )

            apply_official_cursor(
                mapping, request["expected"]["case"], request.get("layout_cursor")
            )
        config = parse_robotics_run_config(mapping, base_dir=path.parent)
    elif slot is not None:
        config = load_configured_robotics(path, overrides=slot_overrides(slot))
    else:
        config = load_configured_robotics(path)
    if slot is not None:
        _check_slot(config, slot, request.get("concurrent") is True)
    driver = request.get("driver", "agent")
    if driver not in APOLLO_DRIVERS or config.driver.type != driver:
        raise ValueError(
            f"Apollo robotics adapter requires the selected {driver} driver"
        )
    if config.execution.resume or config.execution.concurrency != 1:
        raise ValueError("Apollo robotics adapter requires serial, fresh execution")
    if config.memory is not None:
        raise ValueError("Apollo robotics adapter requires task-isolated execution")
    if config.workflow is not None and config.workflow.ensemble is not None:
        raise ValueError("Apollo robotics adapter does not run ensembles")
    return config, load_prepared_inputs(config)


def code_identity(names=("alphaapollo", "alphacore", "alphadiana")) -> dict:
    """Commit and cleanliness of each package's checkout, or its wheel version.

    Cleanliness covers the package directory, including untracked files there
    (they can be imported); files elsewhere in the checkout are not code.
    """
    import importlib
    import importlib.metadata
    import subprocess

    def git(directory, *args):
        done = subprocess.run(
            ["git", "-C", str(directory), *args], capture_output=True, text=True
        )
        return done.stdout.strip() if done.returncode == 0 else None

    def checkout(directory):
        entry = {"path": str(directory)}
        commit = git(directory, "rev-parse", "HEAD")
        if commit is not None:
            status = git(
                directory, "status", "--porcelain", "--untracked-files=all", "--", "."
            )
            entry.update(commit=commit, dirty=status is None or bool(status))
        return entry

    def robotics_sources(base):
        from alphadiana.data_preprocess.robotics import protocols

        # A runner can launch this file in another interpreter. The worker
        # script and the package the child imports can come from different trees.
        worker_file = Path(__file__).resolve()
        protocol_file = Path(protocols.__file__).resolve()
        roots = {}
        for directory, origin in (
            (worker_file.parents[2], worker_file),
            (protocol_file.parents[3], protocol_file),
        ):
            roots.setdefault(directory, set()).add(origin)

        sources = []
        for directory, origins in roots.items():
            if directory == base:
                continue
            source_root = directory.parent if directory.name == "_diana" else directory
            identity = checkout(source_root)
            if "commit" not in identity and source_root.name == "alphadiana_robotics":
                # Look up metadata beside the files. The parent's wheel is
                # typically outside the child interpreter's sys.path.
                for distribution in importlib.metadata.distributions(
                    name="alphadiana-robotics", path=[str(source_root.parent)],
                ):
                    owned_files = {
                        Path(distribution.locate_file(path)).resolve()
                        for path in distribution.files or ()
                    }
                    if origins <= owned_files:
                        identity["version"] = distribution.version
                        break
            sources.append(identity)
        return sources

    identities = {}
    for name in names:
        try:
            module = importlib.import_module(name)
        except ImportError:
            identities[name] = None
            continue
        directory = Path(module.__file__).resolve().parent
        entry = checkout(directory)
        if "commit" not in entry:
            try:
                entry["version"] = importlib.metadata.version(name)
            except importlib.metadata.PackageNotFoundError:
                pass
        if name == "alphadiana":
            sources = robotics_sources(directory)
            if sources:
                entry["robotics_sources"] = sources
        identities[name] = entry
    return identities


# Provenance never copies credentials resolved into a composed recipe.
_RUNTIME_FIELDS = ("agent", "model", "base_url", "api_base", "endpoint", "provider")
_SECRET_WORDS = ("key", "token", "secret", "password", "authorization")


def _settings(value):
    """JSON-safe copy of settings, dropping anything that looks like a secret."""
    if isinstance(value, dict) or hasattr(value, "items"):
        return {
            str(k): _settings(v)
            for k, v in dict(value).items()
            if not any(word in str(k).lower() for word in _SECRET_WORDS)
        }
    if isinstance(value, (list, tuple)):
        return [_settings(v) for v in value]
    return (
        value
        if isinstance(value, (str, int, float, bool)) or value is None
        else str(value)
    )


def _runtime_identity(options) -> dict:
    """Model, endpoint, sampling and thinking settings of one runtime."""
    options = dict(options or {})
    backend = dict(dict(options.get("backend") or {}).get("options") or {})
    identity = {
        key: value
        for source in (backend, options)
        for key, value in source.items()
        if key in _RUNTIME_FIELDS and isinstance(value, str)
    }
    if "sampling" in options:
        identity["sampling"] = _settings(options["sampling"])
    for source in (backend, options):
        for key, value in source.items():
            if any(word in key.lower() for word in ("reasoning", "thinking", "effort")):
                identity[key] = _settings(value)
    return identity


def _observation(options: dict) -> dict:
    """Declared observation switches; ``None`` when the recipe leaves one out."""
    return {
        key: options[key] if type(options.get(key)) is bool else None
        for key in ("enable_depth", "enable_calibration")
    }


def recipe_summary(path: str) -> dict:
    """Facts a reportable run checks, as Apollo resolves the recipe."""
    from alphaapollo.workflows.config import compose_config_mapping
    from alphaapollo.workflows.robotics import parse_robotics_run_config

    mapping = compose_config_mapping(path)
    config = parse_robotics_run_config(mapping, base_dir=Path(path).resolve().parent)
    profile = config.evaluation_profile
    return {
        "sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(),
        "composed_sha256": _composed_digest(mapping),
        "benchmark": None if profile is None else profile.benchmark,
        "episode_timeout_s": None if profile is None else profile.episode_timeout_s,
        "backend": _backend(config)[0],
        "rdsim_launcher": _uses_rdsim_launcher(_backend(config)[1]),
        "observation": _observation(_backend(config)[1]),
        "driver": None if config.driver is None else config.driver.type,
        "execution_concurrency": config.execution.concurrency,
        "resume": config.execution.resume,
        "policy_lifecycle": _policy_lifecycle(config),
        "vla_free": _vla_free(config),
        "runtimes": {
            name: {"type": resource.type} | _runtime_identity(resource.options)
            for name, resource in config.runtimes.items()
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--request", type=Path)
    mode.add_argument("--check", help="JSON list of recipe paths to summarize")
    args = parser.parse_args()
    if args.check is not None:
        paths = json.loads(args.check)
        print(
            json.dumps(
                {
                    "recipes": {path: recipe_summary(path) for path in paths},
                    "code": code_identity(),
                }
            )
        )
        return
    execute(json.loads(args.request.read_text(encoding="utf-8")))


if __name__ == "__main__":
    main()
