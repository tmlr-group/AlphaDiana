"""Read a retained Bio episode into the existing saved-provider evidence contract."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from alphacore.storage import read_bytes

from alphadiana.results.inspection.provider_exchanges import saved_provider_events

LIMIT = 64 * 1024 * 1024


def read_saved_episode(directory, *, identity, expected_sha256=None):
    """Verify retained exchanges without executing tools, models or scoring.

    Identity is supplied explicitly by the importer. Historical absolute times
    and controller rules are never reconstructed from file order or agreement.
    Optional expected hashes bind reads to an operator-verified source inventory.
    """
    root, retained, inventory = Path(directory).absolute(), {}, {}
    if (
        not isinstance(identity, dict)
        or set(identity) != {"task_id", "sample_index", "attempt_id", "execution_id"}
        or any(
            not isinstance(identity[key], str) or not identity[key]
            for key in ("task_id", "attempt_id", "execution_id")
        )
        or type(identity["sample_index"]) is not int
        or identity["sample_index"] < 0
    ):
        raise ValueError(
            "Saved episode requires an explicit task/sample/attempt/execution identity"
        )

    def load(name):
        remaining = LIMIT - sum(len(value) for value in retained.values())
        raw = read_bytes(root, name, limit=max(1, remaining))
        if len(raw) > remaining:
            raise ValueError("Saved episode exceeds its 64 MiB admission")
        sha = hashlib.sha256(raw).hexdigest()
        if expected_sha256 is not None and expected_sha256.get(name) != sha:
            raise ValueError(f"Saved episode source digest changed: {name}")
        value = json.loads(raw)
        # Keep JSON nonfinite constants out of portable snapshots and reports.
        json.dumps(value, allow_nan=False)
        retained[name] = raw
        inventory[name] = {
            "path": name,
            "sha256": sha,
            "bytes": len(raw),
            "pointer": name + "#",
        }
        return value

    messages = load("messages.json")
    if not isinstance(messages, list) or any(not isinstance(m, dict) for m in messages):
        raise ValueError("Saved native messages must be an ordered message list")
    models = [
        i for i, message in enumerate(messages) if message.get("role") == "assistant"
    ]
    if not 1 <= len(models) <= 500:
        raise ValueError("Saved episode requires 1–500 retained physical responses")
    exchanges = []
    for index, mi in enumerate(models):
        request = load(f"request-{index}.json")
        response = load(f"response-{index}.json")
        outcome = load(f"request-outcome-{index}.json")
        if (
            not isinstance(request, dict)
            or not isinstance(request.get("messages"), list)
            or not isinstance(response, dict)
            or not isinstance(response.get("choices"), list)
            or len(response["choices"]) != 1
            or not isinstance(response["choices"][0], dict)
            or response["choices"][0].get("message") != messages[mi]
            or not isinstance(outcome, dict)
        ):
            raise ValueError(
                "Saved request/response correlation does not match native messages"
            )
        elapsed = outcome.get("elapsed_seconds")
        if elapsed is not None and (
            type(elapsed) not in {int, float}
            or not math.isfinite(elapsed)
            or elapsed < 0
        ):
            raise ValueError("Invalid saved request duration")
        exchanges.append(
            {
                "message_index": mi,
                "request": request,
                "usage": response.get("usage"),
                "request_source": inventory[f"request-{index}.json"],
                "response_source": {
                    **inventory[f"response-{index}.json"],
                    "pointer": f"response-{index}.json#/choices/0/message",
                },
                "outcome": outcome,
                "outcome_source": inventory[f"request-outcome-{index}.json"],
            }
        )
    published = load("scores.json")
    controller = load("controller.json")
    timing = load("timing.json")
    model_input = load("model-input.json")
    if not isinstance(model_input, dict) or not isinstance(
        model_input.get("task"), dict
    ):
        raise TypeError("Saved model input requires its explicit public task")
    if not isinstance(published, dict) or any(
        type(value) not in {int, float} or not math.isfinite(value)
        for value in published.values()
    ):
        raise ValueError("Published Bio effects must be finite numbers")
    trace = {
        "schema_version": 1,
        "domain": "bio",
        "identity": dict(identity),
        "source": inventory["messages.json"],
        "messages": messages,
        "exchanges": exchanges,
        "controller": controller,
        "controller_source": inventory["controller.json"],
        "episode_timing": timing,
        "timing_source": inventory["timing.json"],
        "published_source": inventory["scores.json"],
        "model_input_source": inventory["model-input.json"],
        "gaps": ["historical_absolute_execution_intervals_unavailable"],
    }
    initial = model_input.get("task", {}).get("initial_scout")
    if initial is not None:
        scout = load("scout.json")
        result = json.loads(scout["stdout"])["result"]
        trace.update(scout=result, scout_source=inventory["scout.json"])
    record = {
        **identity,
        "metadata": {"execution_id": identity["execution_id"]},
        "agent_name": "bio_saved_episode",
        "predicted": published,
        "score_status": "unavailable",
    }
    evidence = {"schema_version": 1, "saved_provider_trace": trace}
    saved_provider_events(record, evidence)
    # Reread the exact files, with no recursive scan, before admitting a snapshot.
    for name, raw in retained.items():
        if read_bytes(root, name, limit=max(1, len(raw))) != raw:
            raise ValueError("Saved episode changed while being read")
    if expected_sha256 is not None and set(expected_sha256) != set(retained):
        raise ValueError("Saved episode inventory contains unaccounted files")
    return {"record": record, "evidence": evidence, "inventory": inventory}
