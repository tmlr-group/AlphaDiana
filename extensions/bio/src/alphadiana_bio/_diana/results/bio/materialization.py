"""Resolve a declared Bio controller rule without inferring it from agreement."""

from __future__ import annotations

import math


def _source(value):
    if not isinstance(value, dict):
        raise TypeError("Controller evidence requires a source pointer and digest")
    digest, pointer = value.get("sha256"), value.get("pointer")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(c not in "0123456789abcdef" for c in digest)
        or not isinstance(pointer, str)
        or not pointer
    ):
        raise ValueError("Controller evidence requires a source pointer and digest")
    return value


def _number(value):
    return type(value) in {int, float} and math.isfinite(value)


def materialization_report(controller, published):
    """Apply only the explicit initial/state/ordered-patch v1 contract.

    A numeric patch overrides the current value. ``retain_state`` reads that
    candidate from the declared STATE snapshot. Later patches take precedence.
    The report establishes recorded controller lineage, never model-internal use.
    """
    if (
        not isinstance(controller, dict)
        or controller.get("schema_version") != 1
        or controller.get("rule") != "bio-state-patch.v1"
    ):
        return {
            "lineage": "unknown",
            "reason": "No supported recorded controller resolution rule",
        }
    _source(controller.get("source"))
    snapshots = {}
    for kind in ("initial", "state"):
        snapshot = controller.get(kind)
        if not isinstance(snapshot, dict) or not isinstance(
            snapshot.get("effects"), dict
        ):
            raise TypeError("Controller initial/state snapshots require effects")
        _source(snapshot.get("source"))
        if any(
            not isinstance(key, str) or not _number(value)
            for key, value in snapshot["effects"].items()
        ):
            raise ValueError("Controller effects must be finite numeric values")
        snapshots[kind] = snapshot
    values = dict(snapshots["initial"]["effects"])
    origins = {
        key: {"kind": "initial", "source": snapshots["initial"]["source"]}
        for key in values
    }
    patches = controller.get("patches")
    if not isinstance(patches, list):
        raise TypeError("Controller requires an ordered patch list")
    for index, patch in enumerate(patches):
        if not isinstance(patch, dict) or not isinstance(patch.get("values"), dict):
            raise TypeError("Controller patch requires values")
        origin = _source(patch.get("source"))
        for candidate, value in patch["values"].items():
            if not isinstance(candidate, str):
                raise TypeError("Controller patch candidates must be text")
            if value == "retain_state":
                if candidate not in snapshots["state"]["effects"]:
                    raise ValueError(
                        "retain_state candidate is absent from declared STATE snapshot"
                    )
                values[candidate] = snapshots["state"]["effects"][candidate]
                origins[candidate] = {
                    "kind": "retain_state",
                    "patch_index": index,
                    "patch_source": origin,
                    "source": snapshots["state"]["source"],
                }
            elif _number(value):
                values[candidate] = value
                origins[candidate] = {
                    "kind": "numeric_patch",
                    "patch_index": index,
                    "source": origin,
                }
            else:
                raise ValueError("Controller patch must be numeric or retain_state")
    if any(not _number(v) for v in published.values()):
        raise ValueError("Published effects must be finite numeric values")
    mismatched = sorted(
        key
        for key in values.keys() | published.keys()
        if key not in values
        or key not in published
        or abs(values[key] - published[key]) > 1e-12
    )
    return {
        "rule": controller["rule"],
        "source": controller["source"],
        "lineage": "recorded_controller_rule" if not mismatched else "inconsistent",
        "mismatched_candidates": mismatched,
        "effects": values,
        "origins": origins,
        "internal_model_use": "unverified",
    }
