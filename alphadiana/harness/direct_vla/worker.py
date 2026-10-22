"""Run one native robotics episode in its isolated simulator Python runtime.

Usage: python /absolute/path/worker.py --request request.json --output episode.json
Only this sibling module and standard-library dependencies load at startup.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

if __package__:
    from . import native
else:
    # Python already adds this script's directory. Avoid importing alphadiana
    # and its host dependencies into incompatible simulator environments.
    import native


def _validate_request(request):
    if not isinstance(request, dict):
        raise ValueError("request must be an object")
    if not isinstance(request.get("task_id"), str) or not request["task_id"]:
        raise ValueError("task_id must be a nonempty string")
    episode, policy = request.get("episode"), request.get("policy")
    if not isinstance(episode, dict) or not isinstance(policy, dict):
        raise ValueError("episode and policy must be objects")
    if episode.get("benchmark") not in {"liberopro", "robocasa"}:
        raise ValueError("benchmark must be liberopro or robocasa")
    for key in ("suite", "task_name"):
        if not isinstance(episode.get(key), str) or not episode[key]:
            raise ValueError(f"episode.{key} must be a nonempty string")
    integers = [("horizon", 1), ("seed", 0), ("episode_index", 0)]
    if episode["benchmark"] == "liberopro":
        integers.append(("task_index", 0))
    for key, minimum in integers:
        if type(episode.get(key)) is not int or episode[key] < minimum:
            raise ValueError(f"episode.{key} must be an integer >= {minimum}")
    if episode["seed"] >= 2**32 or episode["episode_index"] != 0:
        raise ValueError("the worker requires a uint32 seed and episode_index zero")
    if episode["benchmark"] == "liberopro":
        horizons = {
            "libero_spatial": 220,
            "libero_object": 280,
            "libero_goal": 300,
            "libero_10": 520,
        }
        base, _, perturbation = episode["suite"].rpartition("_")
        if base not in horizons or perturbation not in {
            "object",
            "swap",
            "lan",
            "task",
        }:
            raise ValueError("unsupported published LIBERO-Pro suite")
        if episode["horizon"] != horizons[base]:
            raise ValueError(
                "LIBERO-Pro horizon must match its official base-suite horizon"
            )
    elif episode.get("split") not in {"pretrain", "target"}:
        raise ValueError("RoboCasa split must be pretrain or target")
    for key in ("host", "checkpoint", "runtime_version"):
        if not isinstance(policy.get(key), str) or not policy[key].strip():
            raise ValueError(f"policy.{key} must be a nonempty string")
    if type(policy.get("port")) is not int or not 0 < policy["port"] < 65536:
        raise ValueError("policy.port must be an integer in [1, 65535]")
    if type(policy.get("replan_steps")) is not int or policy["replan_steps"] != 5:
        raise ValueError("the reference OpenPI profiles require replan_steps=5")
    if not isinstance(policy.get("expected_server_metadata", {}), dict):
        raise ValueError("expected_server_metadata must be an object")
    record_dir = request.get("record_dir")
    if not isinstance(record_dir, str) or not Path(record_dir).is_absolute():
        raise ValueError("record_dir must be an absolute path")


def _initial_result(request):
    request = request if isinstance(request, dict) else {}
    episode = request.get("episode", {})
    episode = episode if isinstance(episode, dict) else {}
    return {
        "schema_version": 1,
        "task_id": request.get("task_id"),
        "benchmark": episode.get("benchmark"),
        "task_name": episode.get("task_name"),
        "episode_index": episode.get("episode_index"),
        "seed": episode.get("seed"),
        "success": None,
        "completed": False,
        "stop_reason": "error",
        "action_count": 0,
        "settling_action_count": 0,
        "inference_count": 0,
        "evidence_files": {},
    }


def run_request(request):
    """Return a persisted-result payload; all owned resources close on failure."""
    result = _initial_result(request)
    started = time.monotonic()
    environment = policy = trace = None

    def event(kind, *, required=True, **fields):
        if trace is not None:
            try:
                trace.write(
                    json.dumps(
                        {
                            "event": kind,
                            "elapsed_seconds": time.monotonic() - started,
                            **fields,
                        },
                        allow_nan=False,
                    )
                    + "\n"
                )
                trace.flush()
            except Exception as exc:
                result.update(
                    success=None,
                    completed=False,
                    stop_reason="error",
                    error=f"trace write failed: {type(exc).__name__}: {exc}",
                )
                if required:
                    raise

    def record_settling(phase, index, action):
        if phase == "completed":
            result["settling_action_count"] = index
        event(f"settling_action_{phase}", action_index=index, action=action)

    try:
        _validate_request(request)
        import numpy as np

        record_dir = Path(request["record_dir"])
        record_dir.mkdir(parents=True, exist_ok=True)
        trace_path = record_dir / "trace.jsonl"
        trace = trace_path.open("x", encoding="utf-8")
        evidence = result["evidence_files"]
        evidence["trace"] = str(trace_path)
        request_path = record_dir / "request.json"
        if request_path.exists():
            if json.loads(request_path.read_text(encoding="utf-8")) != request:
                raise ValueError(
                    "record_dir/request.json differs from the worker request"
                )
        else:
            with request_path.open("x", encoding="utf-8") as stream:
                json.dump(request, stream, indent=2, allow_nan=False)
        evidence["request"] = str(request_path)
        episode = request["episode"]
        result["policy"] = {
            "checkpoint_declared": request["policy"]["checkpoint"],
            "runtime_version_declared": request["policy"]["runtime_version"],
            "checkpoint_verified": False,
            "server_metadata_checked": bool(
                request["policy"].get("expected_server_metadata")
            ),
        }
        event(
            "episode_start", benchmark=episode["benchmark"], task_id=request["task_id"]
        )
        policy = native.create_policy(request["policy"])
        metadata_path = record_dir / "server-metadata.json"
        with metadata_path.open("x", encoding="utf-8") as stream:
            json.dump(policy.metadata, stream, indent=2, allow_nan=False)
        evidence["server_metadata"] = str(metadata_path)
        environment = native.create_episode(episode)
        environment.start(record_settling=record_settling)
        success = False
        while result["action_count"] < episode["horizon"] and not success:
            inputs = native.prepare_policy_inputs(
                environment.observe(), episode["benchmark"]
            )
            inference = result["inference_count"] + 1
            input_path = record_dir / f"input-{inference:04d}.npz"
            with input_path.open("xb") as stream:
                np.savez_compressed(stream, **inputs)
            evidence[f"input_{inference:04d}"] = str(input_path)
            result["inference_count"] = inference
            event("inference_started", inference=inference, inputs=str(input_path))
            prediction = policy.infer(inputs)
            if not isinstance(prediction, dict) or "actions" not in prediction:
                raise ValueError("OpenPI response must contain an actions array")
            raw_actions = np.asarray(prediction["actions"])
            if raw_actions.dtype.kind not in "uif":
                raise ValueError("OpenPI actions must be numeric")
            prediction_path = record_dir / f"prediction-{inference:04d}.npy"
            with prediction_path.open("xb") as stream:
                np.save(stream, raw_actions, allow_pickle=False)
            evidence[f"prediction_{inference:04d}"] = str(prediction_path)
            event(
                "inference_returned",
                inference=inference,
                predictions=str(prediction_path),
                shape=list(raw_actions.shape),
            )
            actions = native.validate_actions(raw_actions, episode["benchmark"])
            remaining = episode["horizon"] - result["action_count"]
            for offset, predicted_action in enumerate(
                actions[: min(request["policy"]["replan_steps"], remaining)]
            ):
                action = native.execution_action(predicted_action, episode["benchmark"])
                index = result["action_count"] + 1
                event(
                    "action_attempt",
                    action_index=index,
                    inference=inference,
                    prediction_offset=offset,
                    action=action.tolist(),
                )
                success = environment.step(action)
                if type(success) is not bool:
                    raise ValueError("the native success oracle must return a boolean")
                result["action_count"] = index
                event("action_completed", action_index=index, native_success=success)
                if success:
                    break
        result.update(
            success=success,
            completed=True,
            stop_reason="native_success" if success else "horizon",
        )
    except BaseException as exc:
        result.update(
            success=None,
            completed=False,
            stop_reason="error",
            error=f"{type(exc).__name__}: {exc}",
        )
        event("episode_error", required=False, error=result["error"])
    finally:
        for name, resource in (("environment", environment), ("policy", policy)):
            if resource is None:
                continue
            try:
                resource.close()
            except BaseException as exc:
                error = f"{name} cleanup failed: {type(exc).__name__}: {exc}"
                result.update(
                    success=None,
                    completed=False,
                    stop_reason="error",
                    error="; ".join(filter(None, (result.get("error"), error))),
                )
                event("cleanup_error", required=False, resource=name, error=error)
        result["elapsed_seconds"] = time.monotonic() - started
        event(
            "episode_finished",
            required=False,
            completed=result["completed"],
            success=result["success"],
            stop_reason=result["stop_reason"],
        )
        if trace is not None:
            try:
                trace.close()
            except Exception as exc:
                result.update(
                    success=None,
                    completed=False,
                    stop_reason="error",
                    error=f"trace close failed: {type(exc).__name__}: {exc}",
                )
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        request = json.loads(args.request.read_text(encoding="utf-8"))
        result = run_request(request)
    except BaseException as exc:
        result = _initial_result({})
        result["error"] = f"{type(exc).__name__}: {exc}"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    if not result["completed"]:
        print(result.get("error", "episode incomplete"), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
