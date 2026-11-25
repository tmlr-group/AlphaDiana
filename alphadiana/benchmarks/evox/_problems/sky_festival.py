"""Generate a Sky Festival image from a harness prompt and score the pinned rubric."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import math
from pathlib import Path
from typing import Any


def evaluate_prompt(
    evaluator: Path,
    *,
    prompt: str,
    task_prompt: str,
    client: Any,
    generator_model: str,
    judge_model: str,
) -> dict:
    """Keep the official rubric and scoring while surfacing judge/API failures."""
    specification = importlib.util.spec_from_file_location("_diana_sky_festival_rubric", evaluator)
    if specification is None or specification.loader is None:
        raise RuntimeError("Cannot load the pinned Sky Festival rubric")
    rubric = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(rubric)
    generated = client.responses.create(
        model=generator_model,
        instructions=task_prompt,
        input=prompt,
        tools=[
            {
                "type": "image_generation",
                "quality": "medium",
                "size": "1024x1024",
                "output_format": "png",
            }
        ],
        tool_choice={"type": "image_generation"},
    )
    images = [
        item.result
        for item in generated.output
        if item.type == "image_generation_call" and item.result
    ]
    if len(images) != 1:
        raise RuntimeError("Sky Festival generation must return one image")
    png = base64.b64decode(images[0], validate=True)
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise RuntimeError("Sky Festival generator did not return a PNG image")

    judged = client.chat.completions.create(
        model=judge_model,
        messages=[
            {"role": "system", "content": rubric.SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/png;base64,{images[0]}",
                            "detail": "high",
                        },
                    },
                    {"type": "text", "text": rubric.RUBRIC_PROMPT},
                ],
            },
        ],
        response_format={"type": "json_object"},
        max_completion_tokens=16384,
    )
    parsed = json.loads(judged.choices[0].message.content or "")
    if not isinstance(parsed, dict):
        raise ValueError("Sky Festival judge did not return rubric category scores")
    scores = {}
    for name, maximum in rubric.CATEGORY_MAXES.items():
        value = parsed.get(name)
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError(f"Sky Festival judge returned an invalid {name} score")
        scores[name] = max(0.0, min(float(maximum), value))
    total = sum(scores.values())
    return {
        "combined_score": round(total / 100, 4),
        "raw_total": round(total, 1),
        "rubric_scores": scores,
        "image_sha256": hashlib.sha256(png).hexdigest(),
        "generator_model": generated.model,
        "judge_model": judged.model,
    }
