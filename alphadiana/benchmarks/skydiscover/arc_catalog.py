"""Prepare a native Diana EvoX catalog from original SkyDiscover ARC-AGI-2 assets."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import runpy
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path

from .catalog import _functions, _git, _sha, _tree_digest, _verify_checkout

_TASK_ID = re.compile(r"[a-f0-9]{8}")
_SPLITS = ("evaluation", "training")
_ARC_DIRECTORY = "benchmarks/arc_benchmark"
_ATTEMPTS = {"transform_grid_attempt_1", "transform_grid_attempt_2"}


def _write_json(path: Path, value) -> None:
    # The converter and verifier use position in the ordered challenge map.
    path.write_text(json.dumps(value, ensure_ascii=False) + "\n", encoding="utf-8")


def _arc_tasks(repository: Path, split: str, task_ids: Sequence[str]):
    original_directory = Path("data") / split
    files = _git(
        repository, "ls-tree", "--name-only", f"HEAD:{original_directory}"
    ).splitlines()
    available = {name[:-5] for name in files if name.endswith(".json")}
    if not available or any(not _TASK_ID.fullmatch(task_id) for task_id in available):
        raise ValueError(f"ARC-AGI-2 {split} must contain original task ID JSON files")
    selected = sorted(task_ids or available)
    if len(set(selected)) != len(selected) or set(selected) - available:
        raise ValueError("ARC task IDs must be unique and present in the pinned split")
    challenges, solutions, sources = {}, {}, {}
    for task_id in selected:
        relative = original_directory / f"{task_id}.json"
        path = repository / relative
        if path.is_symlink() or not path.resolve().is_relative_to(repository):
            raise ValueError(
                f"ARC-AGI-2 task must be an original regular file: {relative}"
            )
        source = path.read_bytes()
        original = json.loads(source)
        train, test = original["train"], original["test"]
        if not train or not test:
            raise ValueError(
                f"ARC-AGI-2 task requires training and test pairs: {task_id}"
            )
        # Match SkyDiscover's converter: keep training pairs and remove test labels.
        challenges[task_id] = {
            "train": train,
            "test": [{"input": row["input"]} for row in test],
        }
        solutions[task_id] = [row["output"] for row in test]
        sources[task_id] = {
            "path": relative.as_posix(),
            "sha256": hashlib.sha256(source).hexdigest(),
        }
    return challenges, solutions, sources


def prepare_arc_catalog(
    repository: Path,
    revision: str,
    arc_repository: Path,
    arc_revision: str,
    output: Path,
    *,
    split: str = "evaluation",
    task_ids: Sequence[str] = (),
) -> dict:
    """Prepare the requested original split or subset and return the portable catalog."""
    if split not in _SPLITS:
        raise ValueError("ARC split must be evaluation or training")
    repository, revision = _verify_checkout(repository, revision)
    arc_repository, arc_revision = _verify_checkout(arc_repository, arc_revision)
    output = output.expanduser().resolve()
    if output.is_relative_to(repository) or output.is_relative_to(arc_repository):
        raise ValueError("ARC catalog output must be outside both original checkouts")
    if output.exists():
        raise FileExistsError(
            f"Refusing to overwrite existing ARC catalog output: {output}"
        )

    task_root = repository / _ARC_DIRECTORY
    seed = task_root / "initial_program.py"
    prompt_generator = task_root / "generate_config.py"
    configuration = task_root / "config.yaml"
    evaluator = task_root / "evaluator/evaluator.py"
    final_evaluator = task_root / "post_discovery_eval.py"
    requirements = evaluator.parent / "requirements.txt"
    if task_root.resolve() != task_root or any(
        asset.is_symlink() or not asset.resolve().is_relative_to(task_root)
        for asset in (
            seed,
            prompt_generator,
            configuration,
            evaluator,
            final_evaluator,
            requirements,
        )
    ):
        raise ValueError(
            "ARC preparation requires the original regular SkyDiscover assets"
        )
    if (
        not _ATTEMPTS <= _functions(seed)
        or not {"evaluate", "pass_at_2_accuracy_multi_test"} <= _functions(evaluator)
        or not {"evaluate", "load_program_module"} <= _functions(final_evaluator)
        or "load_task_as_prompt" not in _functions(prompt_generator)
    ):
        raise ValueError(
            "Original SkyDiscover ARC seed, prompt or evaluator interfaces are unsupported"
        )
    dependencies = [
        line.strip()
        for line in requirements.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not dependencies:
        raise ValueError("Original SkyDiscover ARC dependency declarations are missing")
    challenges, solutions, sources = _arc_tasks(arc_repository, split, task_ids)

    def relative(path: Path) -> str:
        return Path(os.path.relpath(path, output)).as_posix()

    # The separate roots make the training evaluator's dataset incapable of
    # resolving a test-label file, even if a caller later changes its flags.
    public_data, protected_data = output / "search-data", output / "protected-data"
    challenge_name = f"arc-agi_{split}_challenges.json"
    public_challenge = public_data / challenge_name
    protected_challenge = protected_data / challenge_name
    protected_solution = protected_data / f"arc-agi_{split}_solutions.json"
    common = {
        "task_family": "arc_agi_2",
        "source_repository": relative(repository),
        "source_revision": revision,
        "seed_file": relative(seed),
        "seed_sha256": _sha(seed),
        "official_config": relative(configuration),
        "official_config_sha256": _sha(configuration),
        "evaluator_file": relative(evaluator),
        "evaluator_sha256": _sha(evaluator),
        "evaluator_tree": relative(evaluator.parent),
        "evaluator_tree_sha256": _tree_digest(evaluator.parent),
        "arc_support_evaluator_file": relative(evaluator),
        "arc_support_evaluator_sha256": _sha(evaluator),
        "dependency_requirements": dependencies,
        "interface": "transform_grid_attempt_1(grid), transform_grid_attempt_2(grid) -> numpy.ndarray",
    }
    output.mkdir(mode=0o700, parents=True)
    try:
        public_data.mkdir()
        protected_data.mkdir(mode=0o700)
        _write_json(public_challenge, challenges)
        _write_json(protected_challenge, challenges)
        _write_json(protected_solution, solutions)
        protected_solution.chmod(0o600)
        search_assets = {relative(public_challenge): _sha(public_challenge)}
        protected_assets = {
            relative(protected_challenge): _sha(protected_challenge),
            relative(protected_solution): _sha(protected_solution),
        }
        final = {
            "evaluator_file": relative(final_evaluator),
            "evaluator_sha256": _sha(final_evaluator),
            "evaluator_tree": relative(task_root),
            "evaluator_tree_sha256": _tree_digest(task_root),
            "data_files": protected_assets,
        }
        prompt_for = runpy.run_path(str(prompt_generator))["load_task_as_prompt"]
        tasks = []
        with tempfile.TemporaryDirectory(prefix=".prompt-", dir=output) as directory:
            prompt_input = Path(directory) / "challenge.json"
            for index, (task_id, challenge) in enumerate(challenges.items()):
                # Call the original formatter with only this task's public inputs.
                _write_json(prompt_input, {task_id: challenge})
                prompt = prompt_for(str(prompt_input), 0)
                if not isinstance(prompt, str) or not prompt.strip():
                    raise ValueError(
                        f"Original ARC prompt generation failed: {task_id}"
                    )
                env = {
                    "ARC_TASK_FILE": split,
                    "TASK_NUM": str(index),
                    "ARC_EVAL_INCLUDE_TEST": "0",
                    "ARC_EVAL_USE_TEST_FOR_SCORE": "0",
                }
                tasks.append(
                    {
                        **common,
                        "id": task_id,
                        "arc_source": {
                            "revision": arc_revision,
                            "split": split,
                            **sources[task_id],
                        },
                        "public_prompt": prompt,
                        "public_prompt_sha256": hashlib.sha256(
                            prompt.encode()
                        ).hexdigest(),
                        "data_files": search_assets,
                        "evaluator_env": {**env, "DATA_ROOT": relative(public_data)},
                        "mode_bindings": {
                            "final_held_out": {
                                **final,
                                "evaluator_env": {
                                    **env,
                                    "DATA_ROOT": relative(protected_data),
                                },
                            },
                        },
                    }
                )
        catalog = {"schema_version": 1, "tasks": tasks}
        staging_catalog = output / ".catalog.json"
        _write_json(staging_catalog, catalog)
        staging_catalog.replace(output / "catalog.json")
        return catalog
    except BaseException:
        shutil.rmtree(output)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repository", type=Path, required=True, help="clean SkyDiscover checkout"
    )
    parser.add_argument(
        "--revision", required=True, help="exact SkyDiscover Git commit"
    )
    parser.add_argument(
        "--arc-repository", type=Path, required=True, help="clean ARC-AGI-2 checkout"
    )
    parser.add_argument(
        "--arc-revision", required=True, help="exact ARC-AGI-2 Git commit"
    )
    parser.add_argument("--split", choices=_SPLITS, default="evaluation")
    parser.add_argument(
        "--task",
        action="append",
        default=[],
        help="original task ID; defaults to the full split",
    )
    parser.add_argument(
        "--output", type=Path, required=True, help="fresh catalog directory"
    )
    args = parser.parse_args()
    catalog = prepare_arc_catalog(
        args.repository,
        args.revision,
        args.arc_repository,
        args.arc_revision,
        args.output,
        split=args.split,
        task_ids=args.task,
    )
    print(
        f"Prepared {len(catalog['tasks'])} ARC tasks in {args.output / 'catalog.json'}"
    )


if __name__ == "__main__":
    main()
