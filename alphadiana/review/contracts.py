"""Versioned rubrics and assessment validation for accepted human/judge reviews."""

from __future__ import annotations

import hashlib
import json
import math


def canonical(value) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )


def digest(value) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be nonempty text")
    return value


def rubric(value):
    if not isinstance(value, dict) or set(value) != {"name", "version", "dimensions"}:
        raise ValueError("rubric requires name, version and dimensions")
    text(value["name"], "rubric name")
    text(value["version"], "rubric version")
    dimensions = value["dimensions"]
    if not isinstance(dimensions, list) or not dimensions or len(dimensions) > 100:
        raise ValueError("rubric requires 1–100 dimensions")
    names = set()
    for item in dimensions:
        if not isinstance(item, dict) or set(item) - {
            "name",
            "type",
            "description",
            "min",
            "max",
            "categories",
        }:
            raise ValueError("invalid rubric dimension")
        name = text(item.get("name"), "dimension name")
        if name in names:
            raise ValueError("duplicate dimension name")
        names.add(name)
        kind = item.get("type")
        if kind not in {"numeric", "boolean", "categorical", "text"}:
            raise ValueError("unsupported dimension type")
        text(item.get("description"), "dimension description")
        if kind == "numeric":
            for key in ("min", "max"):
                bound = item.get(key)
                if bound is not None and (
                    type(bound) not in {int, float} or not math.isfinite(bound)
                ):
                    raise ValueError("numeric bounds must be finite numbers")
            if (
                item.get("min") is not None
                and item.get("max") is not None
                and item["min"] > item["max"]
            ):
                raise ValueError("minimum exceeds maximum")
        elif "min" in item or "max" in item:
            raise ValueError("only numeric dimensions accept bounds")
        if kind == "categorical":
            categories = item.get("categories")
            if (
                not isinstance(categories, list)
                or not categories
                or any(not isinstance(c, str) or not c for c in categories)
            ):
                raise ValueError("categorical dimensions require categories")
            if len(set(categories)) != len(categories):
                raise ValueError("duplicate categories")
        elif "categories" in item:
            raise ValueError("only categorical dimensions accept categories")
    canonical(value)
    return value


def assessment(values, definition):
    if not isinstance(values, dict) or set(values) != {
        d["name"] for d in definition["dimensions"]
    }:
        raise ValueError("assessment must name every rubric dimension")
    for dimension in definition["dimensions"]:
        item = values[dimension["name"]]
        if not isinstance(item, dict) or set(item) - {"state", "value", "error"}:
            raise ValueError("invalid assessment value")
        state = item.get("state")
        if state in {"missing", "error"}:
            if "value" in item:
                raise ValueError("missing/error assessments cannot carry a value")
            if state == "error":
                text(item.get("error"), "evaluator error")
            elif "error" in item:
                raise ValueError("missing assessment cannot carry an error")
            continue
        if state != "present" or "value" not in item or "error" in item:
            raise ValueError("present assessment requires a value")
        v, kind = item["value"], dimension["type"]
        if kind == "numeric":
            if type(v) not in {int, float} or not math.isfinite(v):
                raise ValueError("numeric assessment must be finite")
            if dimension.get("min") is not None and v < dimension["min"]:
                raise ValueError("numeric assessment below minimum")
            if dimension.get("max") is not None and v > dimension["max"]:
                raise ValueError("numeric assessment above maximum")
        elif kind == "boolean" and type(v) is not bool:
            raise ValueError("boolean assessment requires true/false")
        elif kind == "categorical" and v not in dimension["categories"]:
            raise ValueError("unknown assessment category")
        elif kind == "text" and not isinstance(v, str):
            raise ValueError("text assessment requires text")
    canonical(values)
    return values
