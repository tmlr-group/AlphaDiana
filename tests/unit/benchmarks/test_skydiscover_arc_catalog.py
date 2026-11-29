"""Pin ARC task identity and the search/final input separation."""

import json
import subprocess
from pathlib import Path

import pytest

from alphadiana.benchmarks.skydiscover.arc_catalog import prepare_arc_catalog
from alphadiana.benchmarks.skydiscover.benchmark import EvoXNativeBenchmark
from alphadiana.benchmarks.skydiscover.catalog import load_catalog_task
from alphadiana.benchmarks.skydiscover.scorer import _correctness


def _commit(root, files):
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data, encoding="utf-8")

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(root), *args], text=True
        ).strip()

    git("init", "-q")
    git("add", ".")
    git(
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "commit",
        "-qm",
        "fixture",
    )
    return git("rev-parse", "HEAD")


@pytest.fixture
def arc_sources(tmp_path):
    sky = tmp_path / "SkyDiscover fixture"
    prefix = "benchmarks/arc_benchmark/"
    sky_revision = _commit(
        sky,
        {
            prefix + name: data
            for name, data in {
                "initial_program.py": (
                    "raise AssertionError('preparation executed the seed')\n"
                    "def transform_grid_attempt_1(grid): return grid\n"
                    "def transform_grid_attempt_2(grid): return grid\n"
                ),
                "evaluator/evaluator.py": (
                    "raise AssertionError('preparation executed the evaluator')\n"
                    "def evaluate(path): pass\n"
                    "def pass_at_2_accuracy_multi_test(attempts, solutions): pass\n"
                ),
                "post_discovery_eval.py": (
                    "raise AssertionError('preparation executed final evaluation')\n"
                    "def evaluate(): pass\n"
                    "def load_program_module(): pass\n"
                ),
                "generate_config.py": (
                    "import json\n"
                    "def load_task_as_prompt(challenges, index):\n"
                    "    with open(challenges) as stream:\n"
                    "        return str(list(json.load(stream).values())[index]['train'])\n"
                ),
                "evaluator/requirements.txt": "numpy\n",
                "config.yaml": "prompt: {system_message: PLACEHOLDER_REPLACED_BY_GENERATE_CONFIG}\n",
            }.items()
        },
    )
    arc = tmp_path / "ARC-AGI-2 fixture"
    arc_revision = _commit(
        arc,
        {
            f"data/evaluation/{task}.json": json.dumps(
                {
                    "train": [{"input": [[1]], "output": [[train_output]]}],
                    "test": [{"input": [[2]], "output": [[protected_output]]}],
                }
            )
            for task, train_output, protected_output in (
                ("0000000b", 4, 9),
                ("0000000a", 3, 8),
            )
        },
    )
    return sky, sky_revision, arc, arc_revision


def test_prepares_official_ids_and_protected_final_bindings(arc_sources, tmp_path):
    output = tmp_path / "prepared ARC"
    catalog = prepare_arc_catalog(*arc_sources, output)
    assert [row["id"] for row in catalog["tasks"]] == ["0000000a", "0000000b"]
    catalog_path = output / "catalog.json"
    for authority in ("search", "promotion", "final_held_out"):
        task = load_catalog_task(catalog_path, "0000000b", authority)
        env = task["evaluator_env"]
        assert env["ARC_TASK_FILE"] == "evaluation"
        assert env["TASK_NUM"] == "1"
        assert env["ARC_EVAL_INCLUDE_TEST"] == "0"
        assert task["arc_source"]["revision"] == arc_sources[3]
        assert not _correctness(
            task, {"combined_score": 0.0, "runs_successfully": 1.0}, False
        )[0]
        data = Path(env["DATA_ROOT"])
        challenges = json.loads(
            (data / "arc-agi_evaluation_challenges.json").read_text()
        )
        assert challenges["0000000b"]["test"] == [{"input": [[2]]}]
        solutions = data / "arc-agi_evaluation_solutions.json"
        if authority == "final_held_out":
            assert Path(task["evaluator_file"]).name == "post_discovery_eval.py"
            assert json.loads(solutions.read_text())["0000000b"] == [[[9]]]
            assert solutions.stat().st_mode & 0o777 == 0o600
        else:
            assert not solutions.exists()

    benchmark = EvoXNativeBenchmark()
    loaded = benchmark.load_tasks(
        {"catalog": str(catalog_path), "task_id": "0000000b", "authority": "search"}
    )[0]
    public = benchmark.public_task(loaded)
    assert public.task_id == "evox_0000000b"
    assert "[[4]]" in public.problem
    assert "[[9]]" not in public.problem
    assert "protected-data" not in public.problem
    assert "native_task" not in public.metadata

    (output / "protected-data/arc-agi_evaluation_solutions.json").write_text("{}")
    load_catalog_task(catalog_path, "0000000b", "search")
    with pytest.raises(ValueError, match="Evaluator data content changed"):
        load_catalog_task(catalog_path, "0000000b", "final_held_out")


def test_subset_keeps_selected_id_and_rejects_invalid_inputs(arc_sources, tmp_path):
    output = tmp_path / "new"
    with pytest.raises(ValueError, match="must be unique and present"):
        prepare_arc_catalog(*arc_sources, output, task_ids=["0000000c"])
    assert not output.exists()

    prepare_arc_catalog(*arc_sources, output, task_ids=["0000000b"])
    bound = load_catalog_task(output / "catalog.json", "0000000b")
    assert bound["evaluator_env"]["TASK_NUM"] == "0"
    with pytest.raises(FileExistsError):
        prepare_arc_catalog(*arc_sources, output)
