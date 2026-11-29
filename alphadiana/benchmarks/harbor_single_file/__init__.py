"""SkyDiscover's single-file Harbor benchmark format with a bound local image."""

from __future__ import annotations

import argparse
import hashlib
import math
import os
import re
import stat
from pathlib import Path, PurePosixPath

from alphadiana.benchmarks.base import Benchmark, BenchmarkTask, public_text_task
from alphadiana.benchmarks.registry import register_benchmark
from alphadiana.scorer.base import Scorer, ScoreResult
from alphadiana.scorer.registry import register_scorer

from .podman import (
    SkyHarborEvaluationError,
    evaluate,
    inspect_image,
)
from .._source_output import complete_source_output

_NAME = "sky_harbor"
_FIELDS = {
    "id",
    "task_dir",
    "task_tree_sha256",
    "image_id",
    "solution_path",
    "language",
}
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}")
_DIGEST = re.compile(r"[a-f0-9]{64}")
_PATH = re.compile(r"/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+")
_RESERVED_ROOTS = {"tests", "logs", "proc", "sys", "dev", "run", "etc"}
_LANGUAGES = {
    "python": ({".py"}, {"python", "py"}),
    "cpp": ({".cpp", ".cc", ".cxx"}, {"cpp", "c++", "cxx", "cc"}),
    "c": ({".c"}, {"c"}),
    "rust": ({".rs"}, {"rust", "rs"}),
    "go": ({".go"}, {"go", "golang"}),
    "java": ({".java"}, {"java"}),
    "javascript": ({".js", ".mjs"}, {"javascript", "js"}),
    "typescript": ({".ts"}, {"typescript", "ts"}),
    "shell": ({".sh"}, {"shell", "sh", "bash"}),
    "ruby": ({".rb"}, {"ruby", "rb"}),
}
_FENCE = re.compile(r"```([\w+.-]*)[ \t]*\r?\n(.*?)```", re.DOTALL)


def harbor_task_tree_sha256(root: Path) -> str:
    """Identify relative paths, modes and exact bytes of regular Harbor assets."""
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Harbor task_dir must be a directory without symlinks")
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        mode = path.lstat().st_mode
        if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
            raise ValueError(
                "Harbor task tree must contain only regular files and directories"
            )
        relative = os.fsencode(path.relative_to(root).as_posix())
        digest.update(relative + b"\0" + str(mode).encode() + b"\0")
        if stat.S_ISREG(mode):
            contents = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024**2), b""):
                    contents.update(chunk)
            digest.update(contents.digest())
    return digest.hexdigest()


def _verifier_timeout(task_file: Path) -> float:
    if not task_file.exists():
        return 300.0
    try:
        import tomllib
    except ModuleNotFoundError:
        import tomli as tomllib

    with task_file.open("rb") as stream:
        verifier = tomllib.load(stream).get("verifier", {})
    return _positive_timeout(verifier.get("timeout_sec", 300))


def _positive_timeout(value) -> float:
    if type(value) not in {int, float} or not math.isfinite(value) or value <= 0:
        raise ValueError("Harbor verifier timeout must be positive and finite")
    return float(value)


def _task_binding(row: dict) -> tuple[Path, str]:
    if (
        not isinstance(row, dict)
        or set(row) != _FIELDS
        or any(not isinstance(item, str) for item in row.values())
    ):
        raise ValueError(f"Each Harbor task requires exactly {sorted(_FIELDS)}")
    if not _ID.fullmatch(row["id"]) or not _DIGEST.fullmatch(row["task_tree_sha256"]):
        raise ValueError("Harbor requires a safe task id and exact task_tree_sha256")
    if not row["image_id"].startswith("sha256:") or not _DIGEST.fullmatch(
        row["image_id"][7:]
    ):
        raise ValueError("Harbor image_id must be a full sha256 image ID")
    path = PurePosixPath(row["solution_path"])
    if (
        not _PATH.fullmatch(row["solution_path"])
        or len(path.parts) < 3
        or path.as_posix() != row["solution_path"]
        or ".." in path.parts
        or path.parts[1] in _RESERVED_ROOTS
        or row["language"] not in _LANGUAGES
        or path.suffix not in _LANGUAGES[row["language"]][0]
    ):
        raise ValueError(
            "Harbor requires a canonical solution_path matching a supported language"
        )
    root = Path(row["task_dir"]).expanduser()
    if not root.is_absolute():
        raise ValueError("Harbor task_dir must be absolute")
    if harbor_task_tree_sha256(root) != row["task_tree_sha256"]:
        raise ValueError("Harbor task tree digest mismatch")
    instruction = root / "instruction.md"
    if not all(
        (root / asset).is_file()
        for asset in ("instruction.md", "tests/test.sh", "environment/Dockerfile")
    ):
        raise ValueError(
            "Harbor requires instruction.md, environment/Dockerfile and tests/test.sh"
        )
    public = instruction.read_text(encoding="utf-8")
    if not public.strip():
        raise ValueError("Harbor instruction.md is empty")
    return root.resolve(), public


@register_benchmark(_NAME)
class SkyHarborBenchmark(Benchmark):
    name = _NAME

    def load_tasks(self, config: dict) -> list[BenchmarkTask]:
        rows = config.get("tasks")
        if set(config) != {"tasks"} or not isinstance(rows, list) or not rows:
            raise ValueError("Harbor benchmark requires a nonempty tasks list")
        tasks = []
        seen = set()
        for row in rows:
            root, public = _task_binding(row)
            task_id = row["id"]
            if task_id in seen:
                raise ValueError(f"Duplicate Harbor task ID: {task_id}")
            seen.add(task_id)
            prompt = (
                f"{public.rstrip()}\n\nReturn a complete {row['language']} source file for "
                f"`{row['solution_path']}`."
            )
            tasks.append(
                BenchmarkTask(
                    task_id=f"{_NAME}_{task_id}",
                    problem=prompt,
                    ground_truth="<Harbor verifier reward>",
                    metadata={
                        "harbor": {**row, "task_dir": str(root)},
                        "verifier_timeout_seconds": _verifier_timeout(
                            root / "task.toml"
                        ),
                    },
                )
            )
        return tasks

    def public_task(self, task: BenchmarkTask) -> BenchmarkTask:
        return public_text_task(task)

    def default_scorer(self) -> str:
        return _NAME


@register_scorer(_NAME)
class SkyHarborScorer(Scorer):
    name = _NAME

    @classmethod
    def resolve_config(cls, config: dict) -> dict:
        if set(config) - {"timeout_seconds"}:
            raise ValueError("Harbor scorer only accepts timeout_seconds")
        if "timeout_seconds" not in config:
            return {}
        return {"timeout_seconds": _positive_timeout(config["timeout_seconds"])}

    def setup(self, config: dict) -> None:
        self._timeout = self.resolve_config(config).get("timeout_seconds")

    def validate_task(self, task: BenchmarkTask) -> None:
        row = task.metadata["harbor"]
        _task_binding(row)
        inspect_image(row["image_id"])

    def score_contract(self) -> dict:
        return {
            "schema_version": 1,
            "kind": "continuous",
            "primary_metric": "combined_score",
        }

    def score(self, task: BenchmarkTask, response) -> ScoreResult:
        row = task.metadata["harbor"]
        root, _ = _task_binding(row)
        source = complete_source_output(response) or ""
        blocks = _FENCE.findall(source)
        if blocks:
            languages = _LANGUAGES[row["language"]][1]
            matching = [
                body
                for label, body in blocks
                if not label or label.lower() in languages
            ]
            source = matching[0] if len(matching) == 1 else ""
        if not source.strip():
            raise SkyHarborEvaluationError(
                "Harbor submission requires one complete source file"
            )
        timeout = self._timeout or task.metadata["verifier_timeout_seconds"]
        outcome = evaluate(root, row["image_id"], row["solution_path"], source, timeout)
        if harbor_task_tree_sha256(root) != row["task_tree_sha256"]:
            raise SkyHarborEvaluationError(
                "Harbor task assets changed during evaluation"
            )
        return ScoreResult(
            correct=None,
            score=outcome.reward,
            expected=task.ground_truth,
            predicted="<submitted source>",
            rationale="Harbor single-file reward",
            metadata={
                "score_contract": self.score_contract(),
                "metrics": {**outcome.metrics, "combined_score": outcome.reward},
                "task_tree_sha256": row["task_tree_sha256"],
                "image_id": row["image_id"],
                "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
                "test_exit_code": outcome.test_exit_code,
                "reward_file": outcome.reward_file,
                "verifier_isolation": "shared_candidate_container",
            },
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m alphadiana.benchmarks.harbor_single_file",
        description="Print the Harbor task tree SHA-256",
    )
    parser.add_argument("task_dir", type=Path)
    print(harbor_task_tree_sha256(parser.parse_args().task_dir))
