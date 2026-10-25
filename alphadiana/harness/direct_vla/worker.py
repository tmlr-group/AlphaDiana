"""Run one native robotics episode in its isolated simulator Python runtime.

Usage: python /absolute/path/worker.py --request request.json --output episode.json

The agent writes the request from validated configuration and reads the result.
Diana is not installed in simulator interpreters, so this script imports only
its sibling ``native`` module, NumPy, and the standard library.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

if __package__:
    from . import native
else:
    # Run as a script: Python puts this directory, not Diana, on sys.path.
    import native

RESULT_SCHEMA_VERSION = 1


class EpisodeRecord:
    """The episode's JSONL trace; evidence files sit beside it."""

    def __init__(self, directory: Path, started: float) -> None:
        self.directory = directory
        self._started = started
        self._trace = (directory / "trace.jsonl").open("x", encoding="utf-8")

    def event(self, kind: str, **fields: Any) -> None:
        entry = {"event": kind, "elapsed_seconds": time.monotonic() - self._started}
        self._trace.write(json.dumps({**entry, **fields}, allow_nan=False) + "\n")
        self._trace.flush()

    def close(self, **final_fields: Any) -> None:
        """Write the closing event; the file closes even if that write fails."""
        try:
            self.event("episode_finished", **final_fields)
        finally:
            self._trace.close()


def _initial_result(request: dict) -> dict:
    episode = request.get("episode", {})
    return {
        "schema_version": RESULT_SCHEMA_VERSION,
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
    }


def _fail(result: dict, error: str) -> None:
    """Invalidate any provisional outcome, keeping earlier error messages."""
    message = "; ".join(filter(None, (result.get("error"), error)))
    result.update(success=None, completed=False, stop_reason="error", error=message)


def _note(record: EpisodeRecord | None, kind: str, **fields: Any) -> None:
    """Trace a failure on a best-effort basis; the result already records it."""
    if record is not None:
        try:
            record.event(kind, **fields)
        except Exception:
            pass


def _run_policy(
    environment, policy, record: EpisodeRecord, result: dict, episode: dict
) -> bool:
    """Alternate inference and chunk execution; return whether the task succeeded."""
    benchmark, horizon = episode["benchmark"], episode["horizon"]
    while result["action_count"] < horizon:
        inputs = native.prepare_policy_inputs(environment.observe(), benchmark)
        inference = result["inference_count"] + 1
        input_path = record.directory / f"input-{inference:04d}.npz"
        with input_path.open("xb") as stream:
            np.savez_compressed(stream, **inputs)
        result["inference_count"] = inference
        record.event("inference_started", inference=inference, inputs=str(input_path))
        prediction = policy.infer(inputs)
        if not isinstance(prediction, dict) or "actions" not in prediction:
            raise ValueError("OpenPI response must contain an actions array")
        chunk = np.asarray(prediction["actions"])
        if chunk.dtype.kind not in "uif":
            raise ValueError("OpenPI actions must be numeric")
        prediction_path = record.directory / f"prediction-{inference:04d}.npy"
        with prediction_path.open("xb") as stream:
            np.save(stream, chunk, allow_pickle=False)
        record.event(
            "inference_returned",
            inference=inference,
            predictions=str(prediction_path),
            shape=list(chunk.shape),
        )
        actions = native.executable_actions(
            chunk, benchmark, horizon - result["action_count"]
        )
        for offset, action in enumerate(actions):
            index = result["action_count"] + 1
            record.event(
                "action_attempt",
                action_index=index,
                inference=inference,
                prediction_offset=offset,
                action=action.tolist(),
            )
            success = environment.step(action)
            result["action_count"] = index
            record.event("action_completed", action_index=index, native_success=success)
            if success:
                return True
    return False


def run_request(request: dict) -> dict:
    """Run one episode and return its result; owned resources close on every path."""
    result = _initial_result(request)
    started = time.monotonic()
    record = environment = policy = None

    def record_settling(phase: str, index: int, action: list[float]) -> None:
        if phase == "completed":
            result["settling_action_count"] = index
        record.event(f"settling_action_{phase}", action_index=index, action=action)

    try:
        episode, policy_config = request["episode"], request["policy"]
        record_dir = Path(request["record_dir"])
        record_dir.mkdir(parents=True, exist_ok=True)
        record = EpisodeRecord(record_dir, started)
        result["policy"] = {
            "checkpoint_declared": policy_config["checkpoint"],
            "runtime_version_declared": policy_config["runtime_version"],
            "checkpoint_verified": False,
            "server_metadata_checked": bool(
                policy_config.get("expected_server_metadata")
            ),
        }
        record.event(
            "episode_start", benchmark=episode["benchmark"], task_id=request["task_id"]
        )
        policy = native.OpenPIPolicy(policy_config)
        metadata_path = record_dir / "server-metadata.json"
        with metadata_path.open("x", encoding="utf-8") as stream:
            json.dump(policy.metadata, stream, indent=2, allow_nan=False)
        environment = native.create_episode(episode)
        environment.start(record_settling)
        success = _run_policy(environment, policy, record, result, episode)
        result.update(
            success=success,
            completed=True,
            stop_reason="native_success" if success else "horizon",
        )
    except BaseException as exc:
        _fail(result, f"{type(exc).__name__}: {exc}")
        _note(record, "episode_error", error=result["error"])
    finally:
        for name, resource in (("environment", environment), ("policy", policy)):
            if resource is None:
                continue
            try:
                resource.close()
            except BaseException as exc:
                error = f"{name} cleanup failed: {type(exc).__name__}: {exc}"
                _fail(result, error)
                _note(record, "cleanup_error", resource=name, error=error)
        result["elapsed_seconds"] = time.monotonic() - started
        if record is not None:
            try:
                record.close(
                    completed=result["completed"],
                    success=result["success"],
                    stop_reason=result["stop_reason"],
                )
            except Exception as exc:
                _fail(result, f"trace write failed: {type(exc).__name__}: {exc}")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        result = run_request(json.loads(args.request.read_text(encoding="utf-8")))
    except Exception as exc:
        result = _initial_result({})
        _fail(result, f"{type(exc).__name__}: {exc}")
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    if not result["completed"]:
        print(result["error"], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
