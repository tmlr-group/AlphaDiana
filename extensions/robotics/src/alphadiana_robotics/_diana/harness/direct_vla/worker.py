"""Run one native robotics task stream in its isolated simulator Python runtime.

Usage: python /absolute/path/worker.py --request request.json --output stream.json

A stream is the official evaluator's sequence of episodes for one task: one
environment and one policy connection, reset between episodes. The agent writes
the request from validated configuration and reads the result. Diana is not
installed in simulator interpreters. This script uses its sibling ``native``
and ``provenance`` modules, NumPy, the standard library, and Core's optional
OpenPI transport when connecting the policy.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

if __package__:
    from . import native, provenance
else:
    # Run as a script: Python puts this directory, not Diana, on sys.path.
    import native
    import provenance

# Validated by alphadiana.scorer.native_episode; bump both on any shape change.
RESULT_SCHEMA_VERSION = 2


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


def _identity(stream: dict) -> dict:
    identity = {
        key: stream.get(key) for key in ("benchmark", "suite", "task_name", "seed")
    }
    for key in ("initial_state_start", "extra_episode_steps", "source_revision"):
        if key in stream:
            identity[key] = stream[key]
    return identity


def _episode_result(stream: dict, index: int) -> dict:
    return {
        "schema_version": RESULT_SCHEMA_VERSION,
        **_identity(stream),
        "episode_index": index,
        "success": None,
        "completed": False,
        "stop_reason": "error",
        "action_count": 0,
        "settling_action_count": 0,
        "inference_count": 0,
    }


def _stream_result(stream: dict) -> dict:
    return {
        "schema_version": RESULT_SCHEMA_VERSION,
        **_identity(stream),
        "episode_count": stream.get("episode_count"),
        "completed": False,
        "episodes": [],
    }


def _join_error(result: dict, error: str) -> str:
    return "; ".join(filter(None, (result.get("error"), error)))


def _fail_episode(result: dict, error: str, stop_reason: str = "error") -> None:
    """Invalidate a provisional episode outcome, keeping earlier error messages.

    ``error`` stops the stream; ``invalid`` (an unmeasurable episode on a
    working environment) leaves the stream running.
    """
    result.update(
        success=None,
        completed=False,
        stop_reason=stop_reason,
        error=_join_error(result, error),
    )


def _fail_stream(result: dict, error: str) -> None:
    result.update(completed=False, error=_join_error(result, error))


def _note(record: EpisodeRecord | None, kind: str, **fields: Any) -> None:
    """Trace a failure on a best-effort basis; the result already records it."""
    if record is not None:
        try:
            record.event(kind, **fields)
        except Exception:
            pass


def _run_policy(
    environment, policy, record: EpisodeRecord, result: dict, stream: dict
) -> bool:
    """Alternate inference and chunk execution; return whether the task succeeded."""
    benchmark, horizon = stream["benchmark"], stream["horizon"]
    while result["action_count"] < horizon:
        inputs = native.prepare_policy_inputs(environment.observe(), benchmark)
        inference = result["inference_count"] + 1
        input_path = record.directory / f"input-{inference:04d}.npz"
        with input_path.open("xb") as file:
            np.savez_compressed(file, **inputs)
        result["inference_count"] = inference
        record.event("inference_started", inference=inference, inputs=str(input_path))
        prediction = policy.infer(inputs)
        if not isinstance(prediction, dict) or "actions" not in prediction:
            raise ValueError("OpenPI response must contain an actions array")
        chunk = np.asarray(prediction["actions"])
        if chunk.dtype.kind not in "uif":
            raise ValueError("OpenPI actions must be numeric")
        prediction_path = record.directory / f"prediction-{inference:04d}.npy"
        with prediction_path.open("xb") as file:
            np.save(file, chunk, allow_pickle=False)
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


def _run_episode(
    environment, policy, stream: dict, index: int, directory: Path
) -> dict:
    """Run one episode of the open stream; its outcome is final when this returns."""
    result = _episode_result(stream, index)
    started = time.monotonic()
    record = None

    def record_settling(phase: str, step: int, action: list[float]) -> None:
        if phase == "completed":
            result["settling_action_count"] = step
        record.event(f"settling_action_{phase}", action_index=step, action=action)

    try:
        directory.mkdir()
        record = EpisodeRecord(directory, started)
        record.event("episode_start", episode_index=index)
        environment.start_episode(index, record_settling)
        success = _run_policy(environment, policy, record, result, stream)
        result.update(
            success=success,
            completed=True,
            stop_reason="native_success" if success else "horizon",
        )
    except native.InvalidEpisode as exc:
        _fail_episode(result, f"{type(exc).__name__}: {exc}", stop_reason="invalid")
        _note(record, "episode_invalid", error=result["error"])
    except BaseException as exc:
        _fail_episode(result, f"{type(exc).__name__}: {exc}")
        _note(record, "episode_error", error=result["error"])
    finally:
        result["elapsed_seconds"] = time.monotonic() - started
        if record is not None:
            try:
                record.close(
                    completed=result["completed"],
                    success=result["success"],
                    stop_reason=result["stop_reason"],
                )
            except Exception as exc:
                _fail_episode(
                    result, f"trace write failed: {type(exc).__name__}: {exc}"
                )
    return result


def _verify_runtime(environment, stream: dict, record_dir: Path) -> None:
    """Record the runtime the stream uses; refuse any but the supported one."""
    options = (
        {"source_revision": stream["source_revision"]}
        if "source_revision" in stream
        else {}
    )
    measured = provenance.measure(
        stream["benchmark"], environment.asset_files(), **options
    )
    with (record_dir / "runtime.json").open("x", encoding="utf-8") as file:
        json.dump(measured, file, indent=2, allow_nan=False)
    problems = provenance.mismatches(
        stream["benchmark"], measured, stream.get("asset_sha256", {}), **options
    )
    if problems:
        raise provenance.RuntimeMismatch(
            "unsupported simulator runtime: " + "; ".join(problems)
        )


def run_request(request: dict) -> dict:
    """Run the stream's episodes in order; owned resources close on every path.

    A runtime that differs from the supported one fails the stream before the
    policy connection. The stream stops at the first episode that fails at runtime;
    an invalid episode stays unscored and the next one runs. The stream is
    complete only if it reached its last episode and cleanup succeeded.
    """
    stream = request.get("stream", {})
    result = _stream_result(stream)
    started = time.monotonic()
    environment = policy = None
    try:
        policy_config = request["policy"]
        record_dir = Path(request["record_dir"])
        record_dir.mkdir(parents=True, exist_ok=True)
        result["policy"] = {
            "checkpoint_declared": policy_config["checkpoint"],
            "runtime_version_declared": policy_config["runtime_version"],
            "checkpoint_verified": False,
            "server_metadata_checked": bool(
                policy_config.get("expected_server_metadata")
            ),
        }
        # Check the local runtime before touching the shared policy server.
        environment = native.create_stream(stream)
        _verify_runtime(environment, stream, record_dir)
        policy = native.OpenPIPolicy(policy_config)
        metadata_path = record_dir / "server-metadata.json"
        with metadata_path.open("x", encoding="utf-8") as file:
            json.dump(policy.metadata, file, indent=2, allow_nan=False)
        for index in range(stream["episode_count"]):
            directory = record_dir / f"episode-{index:03d}"
            episode = _run_episode(environment, policy, stream, index, directory)
            result["episodes"].append(episode)
            if episode["stop_reason"] == "error":
                _fail_stream(result, f"episode {index}: {episode['error']}")
                break
        else:
            result["completed"] = True
    except BaseException as exc:
        _fail_stream(result, f"{type(exc).__name__}: {exc}")
    finally:
        for name, resource in (("environment", environment), ("policy", policy)):
            if resource is None:
                continue
            try:
                resource.close()
            except BaseException as exc:
                _fail_stream(
                    result, f"{name} cleanup failed: {type(exc).__name__}: {exc}"
                )
        result["elapsed_seconds"] = time.monotonic() - started
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    # The OpenPI client reports connection waits at INFO; keep them in worker.log.
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    try:
        result = run_request(json.loads(args.request.read_text(encoding="utf-8")))
    except Exception as exc:
        result = _stream_result({})
        _fail_stream(result, f"{type(exc).__name__}: {exc}")
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
        file.write("\n")
    if not result["completed"]:
        print(result["error"], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
