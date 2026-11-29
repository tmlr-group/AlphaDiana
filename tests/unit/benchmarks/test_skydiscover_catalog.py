"""Portable catalog preparation validates original bytes without executing them."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from types import MappingProxyType, SimpleNamespace

from alphadiana.benchmarks.skydiscover import catalog as preparer_module
from alphadiana.benchmarks.skydiscover.benchmark import EvoXNativeBenchmark
from alphadiana.benchmarks.skydiscover.catalog import (
    _tree_digest,
    load_catalog_task,
    validate_native_task,
    validate_runtime_dependencies,
)


@pytest.fixture
def preparer():
    return preparer_module


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "another user" / "SkyDiscover"
    task = root / "benchmarks/math/circle_packing"
    (task / "evaluator").mkdir(parents=True)
    (task / "initial_program.py").write_text(
        "raise AssertionError('Preparation must not execute the seed')\n"
        "def run_packing():\n    raise NotImplementedError\n"
    )
    (task / "evaluator.py").write_text(
        "raise AssertionError('Preparation must not execute the verifier')\n"
        "def evaluate(path):\n    raise NotImplementedError\n"
        "def run_with_timeout(path, timeout_seconds=20):\n    raise NotImplementedError\n"
        "def validate_packing(centers, radii):\n    raise NotImplementedError\n"
    )
    (task / "config.yaml").write_text(
        yaml.safe_dump(
            {"prompt": {"system_message": "CONSTRUCTED original public task: naïve circle.\n"}}
        ),
        encoding="utf-8",
    )
    (task / "requirements.txt").write_text("numpy\nscipy>=1.14\n")
    (task / "evaluator/requirements.txt").write_text("# Verifier requirements\nnumpy\n")
    (task / "evaluator/README.md").write_text(
        "All original verifier assets remain unchanged.\n"
    )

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
        "Original fixture",
    )
    return root, task, git("rev-parse", "HEAD"), git


def _resolved(catalog, parent):
    task = dict(catalog["tasks"][0])
    for key in (
        "source_repository",
        "seed_file",
        "evaluator_file",
        "evaluator_tree",
        "official_config",
    ):
        assert not Path(task[key]).is_absolute()
        task[key] = str((parent / task[key]).resolve())
    return task


def test_prepares_original_relative_assets_without_mutation_or_execution(
    preparer, checkout, tmp_path
):
    root, task_root, revision, git = checkout
    before = {
        path.relative_to(task_root): path.read_bytes()
        for path in task_root.rglob("*")
        if path.is_file()
    }
    output = tmp_path / "portable results" / "catalog.json"
    catalog = preparer.prepare_catalog(root, revision, "circle_packing_square", output)
    assert json.loads(output.read_text(encoding="utf-8")) == catalog
    task = _resolved(catalog, output.parent)
    assert task["evaluator_tree_sha256"] == _tree_digest(task_root)
    assert (
        task["evaluator_sha256"]
        == hashlib.sha256(before[Path("evaluator.py")]).hexdigest()
    )
    assert task["dependency_requirements"] == ["numpy", "scipy>=1.14"]
    assert task["public_prompt"] == "CONSTRUCTED original public task: naïve circle.\n"
    for authority in ("search", "promotion"):
        assert validate_native_task(task, authority)["source_revision"] == revision
    assert before == {
        path.relative_to(task_root): path.read_bytes()
        for path in task_root.rglob("*")
        if path.is_file()
    }
    assert git("status", "--porcelain", "--untracked-files=all") == ""


@pytest.mark.parametrize(
    "invalid", ["dirty", "revision", "inside", "existing", "unsupported"]
)
def test_refuses_invalid_inputs_before_creating_catalog(
    preparer, checkout, tmp_path, invalid
):
    root, task, revision, _ = checkout
    output = tmp_path / "new" / "catalog.json"
    task_id = "circle_packing_square"
    if invalid == "dirty":
        (task / "initial_program.py").write_text("changed original\n")
    elif invalid == "revision":
        revision = "0" * 40
    elif invalid == "inside":
        output = root / "generated.json"
    elif invalid == "existing":
        output.parent.mkdir()
        output.write_text("retained caller material")
    else:
        task_id = "unimplemented_benchmark"
    with pytest.raises((ValueError, FileExistsError)):
        preparer.prepare_catalog(root, revision, task_id, output)
    if invalid == "existing":
        assert output.read_text() == "retained caller material"
    else:
        assert not output.exists()


@pytest.mark.parametrize(
    "invalid", ["symlink", "task-symlink", "interface", "requirements"]
)
def test_rejects_unsupported_original_asset_shapes(
    preparer, checkout, tmp_path, invalid
):
    root, task, _, git = checkout
    if invalid == "symlink":
        (task / "outside.py").symlink_to(tmp_path / "outside.py")
    elif invalid == "task-symlink":
        moved = task.with_name("relocated-circle")
        task.rename(moved)
        task.symlink_to(moved, target_is_directory=True)
    elif invalid == "interface":
        (task / "initial_program.py").write_text("def unrelated(): pass\n")
    else:
        (task / "requirements.txt").write_text(
            "numpy @ https://example.invalid/numpy.whl\n"
        )
    git("add", ".")
    git(
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "commit",
        "-qm",
        "Unsupported fixture",
    )
    output = tmp_path / "new" / "catalog.json"
    with pytest.raises(ValueError):
        preparer.prepare_catalog(
            root, git("rev-parse", "HEAD"), "circle_packing_square", output
        )
    assert not output.exists()


def test_exclusive_publication_retains_a_competing_output(
    preparer, checkout, tmp_path, monkeypatch
):
    root, _, revision, _ = checkout
    output = tmp_path / "new results" / "catalog.json"

    def competing_writer(temporary, destination):
        assert destination == output and Path(temporary).is_file()
        output.write_text("Another writer's material")
        raise FileExistsError("Constructed publication race")

    monkeypatch.setattr(preparer.os, "link", competing_writer)
    with pytest.raises(FileExistsError):
        preparer.prepare_catalog(root, revision, "circle_packing_square", output)
    assert output.read_text() == "Another writer's material"
    assert list(output.parent.glob(".catalog-*")) == []


@pytest.mark.parametrize("help_only", [True, False])
def test_cli_help_and_missing_dependency_diagnostic_without_optional_packages(
    tmp_path, help_only
):
    script = """
import importlib.abc,runpy,sys
class WithoutDependencies(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname.split('.')[0] in ({'packaging','alphadiana'} if '--help' in sys.argv else {'packaging'}):
   raise ModuleNotFoundError('Constructed missing optional dependency',name=fullname)
sys.meta_path.insert(0,WithoutDependencies())
module=sys.argv[1]
sys.argv=[module,*sys.argv[2:]]
runpy.run_module(module,run_name='__main__')
"""
    args = (
        ["--help"]
        if help_only
        else [
            "--repository",
            str(tmp_path),
            "--revision",
            "0" * 40,
            "--task",
            "circle_packing_square",
            "--output",
            str(tmp_path / "catalog.json"),
        ]
    )
    result = subprocess.run(
        [sys.executable, "-c", script, "alphacore_cli.evaluation.evox_catalog", *args],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if help_only:
        assert result.returncode == 0 and "--repository" in result.stdout
    else:
        assert (
            result.returncode == 1
            and "Preparation dependency missing (packaging)" in result.stderr
        )
        assert "[evox-native]" in result.stderr and "Traceback" not in result.stderr
    assert not (tmp_path / "catalog.json").exists()


def test_cli_needs_no_model_auth_and_accepts_paths_with_spaces(checkout, tmp_path):
    root, _, revision, _ = checkout
    output = tmp_path / "new results" / "catalog.json"
    environment = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    for key in ("OPENAI_API_KEY", "HEBE_PI_API_KEY", "HEBE_SOURCE_TOKEN"):
        environment.pop(key, None)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "alphacore_cli.evaluation.evox_catalog",
            "--repository",
            str(root),
            "--revision",
            revision,
            "--task",
            "circle_packing_square",
            "--output",
            str(output),
        ],
        capture_output=True,
        text=True,
        timeout=20,
        env=environment,
    )
    assert result.returncode == 0, result.stderr
    assert "Prepared circle_packing_square" in result.stdout
    assert json.loads(output.read_text(encoding="utf-8"))["schema_version"] == 1


def test_catalog_paths_do_not_depend_on_cwd_and_public_task_has_no_private_binding(
    preparer, checkout, tmp_path, monkeypatch
):
    root, _, revision, _ = checkout
    output = tmp_path / "portable results" / "catalog.json"
    preparer.prepare_catalog(root, revision, "circle_packing_square", output)
    unrelated = tmp_path / "different current directory"
    unrelated.mkdir()
    monkeypatch.chdir(unrelated)
    resolved = load_catalog_task(output, "circle_packing_square", "promotion")
    assert resolved["source_repository"] == str(root)
    assert resolved["authority"] == "promotion"
    benchmark = EvoXNativeBenchmark()
    assert benchmark.requires_serial_execution is True
    task = benchmark.load_tasks(
        {
            "catalog": str(output),
            "task_id": "circle_packing_square",
            "authority": "search",
        }
    )[0]
    public = benchmark.public_task(task)
    assert public.task_id == task.task_id
    assert (
        public.ground_truth is None
        and public.metadata == {}
        and public.attachments == {}
    )
    assert "run_packing" in public.problem
    assert "call-by-value" in public.problem
    assert str(root) not in public.problem and str(output.parent) not in public.problem
    assert (
        "native_task" not in public.problem and "evaluator_sha256" not in public.problem
    )
    assert (
        task.metadata["native_task"]["evaluator_sha256"] == resolved["evaluator_sha256"]
    )


def test_direct_binding_accepts_immutable_mappings_without_mutating_them(
    preparer, checkout, tmp_path
):
    root, _, revision, _ = checkout
    output = tmp_path / "catalog.json"
    value = preparer.prepare_catalog(root, revision, "circle_packing_square", output)
    task = _resolved(value, output.parent)

    def freeze(value):
        if isinstance(value, dict):
            return MappingProxyType({key: freeze(item) for key, item in value.items()})
        if isinstance(value, list):
            return tuple(freeze(item) for item in value)
        return value

    immutable = freeze(task)
    loaded = EvoXNativeBenchmark().load_tasks(
        freeze({"task": immutable, "authority": "search"})
    )
    assert loaded[0].task_id == "evox_circle_packing_square"
    assert loaded[0].metadata["native_task"]["authority"] == "search"
    assert "authority" not in immutable


@pytest.mark.parametrize(
    "config",
    [
        {"task": {}, "catalog": "catalog.json", "task_id": "id", "authority": "search"},
        {"catalog": "catalog.json", "task_id": "id"},
        {"task": {}, "authority": "search", "unknown": True},
    ],
)
def test_benchmark_refuses_conflicting_or_ambiguous_configuration(config):
    with pytest.raises(ValueError, match="configuration forms cannot be combined"):
        EvoXNativeBenchmark().load_tasks(config)


@pytest.mark.parametrize(
    "field",
    [
        "seed_sha256",
        "public_prompt_sha256",
        "evaluator_sha256",
        "evaluator_tree_sha256",
        "official_config_sha256",
    ],
)
def test_every_declared_provenance_digest_is_rechecked(
    preparer, checkout, tmp_path, field
):
    root, _, revision, _ = checkout
    output = tmp_path / "catalog.json"
    value = preparer.prepare_catalog(root, revision, "circle_packing_square", output)
    task = _resolved(value, output.parent)
    task[field] = "0" * 64
    with pytest.raises(ValueError, match="changed"):
        validate_native_task(task)


def test_catalog_resolves_private_mode_assets_helpers_and_data(
    preparer, checkout, tmp_path, monkeypatch
):
    root, _, revision, _ = checkout
    output = tmp_path / "catalog.json"
    value = preparer.prepare_catalog(root, revision, "circle_packing_square", output)
    private = tmp_path / "private"
    private.mkdir()
    verifier = private / "post_discovery_eval.py"
    verifier.write_text("# synthetic private verifier, never executed\n")
    support = private / "evaluator.py"
    support.write_text("# synthetic original support, never executed\n")
    data = tmp_path / "answers.json"
    data.write_text('{"synthetic_private_label": 7}')
    helper = tmp_path / "public_helper.py"
    helper.write_text("# explicitly public helper\n")
    task = value["tasks"][0]
    task["helper_files"] = {"public_helper.py": "public_helper.py"}
    task["helper_sha256"] = {
        "public_helper.py": hashlib.sha256(helper.read_bytes()).hexdigest()
    }
    task["arc_support_evaluator_file"] = "private/evaluator.py"
    task["arc_support_evaluator_sha256"] = hashlib.sha256(
        support.read_bytes()
    ).hexdigest()
    task["mode_bindings"] = {
        "final_held_out": {
            "evaluator_file": "private/post_discovery_eval.py",
            "evaluator_sha256": hashlib.sha256(verifier.read_bytes()).hexdigest(),
            "evaluator_tree": "private",
            "evaluator_tree_sha256": _tree_digest(private),
            "data_files": {
                "answers.json": hashlib.sha256(data.read_bytes()).hexdigest()
            },
            "evaluator_env": {
                "ARC_TASK_FILE": "answers.json",
                "ARC_EVAL_INCLUDE_TEST": "1",
            },
        }
    }
    output.write_text(json.dumps(value), encoding="utf-8")
    monkeypatch.chdir(root)
    bound = load_catalog_task(output, "circle_packing_square", "final_held_out")
    assert bound["evaluator_file"] == str(verifier)
    assert bound["arc_support_evaluator_file"] == str(support)
    assert bound["helper_files"]["public_helper.py"] == str(helper)
    assert bound["evaluator_env"]["ARC_TASK_FILE"] == str(data)
    data.write_text("changed private label")
    with pytest.raises(ValueError, match="Evaluator data content changed"):
        load_catalog_task(output, "circle_packing_square", "final_held_out")


@pytest.mark.parametrize("bindings", [None, {}, {"final_held_out": {}}])
def test_held_out_authority_cannot_silently_reuse_base_evaluation(
    preparer, checkout, tmp_path, bindings
):
    root, _, revision, _ = checkout
    output = tmp_path / "catalog.json"
    value = preparer.prepare_catalog(root, revision, "circle_packing_square", output)
    task = _resolved(value, output.parent)
    if bindings is not None:
        task["mode_bindings"] = bindings
    with pytest.raises(ValueError, match="explicit nonempty mode binding"):
        validate_native_task(task, "final_held_out")
    for authority in ("search", "promotion"):
        assert validate_native_task(task, authority)["authority"] == authority


@pytest.mark.parametrize(
    "invalid", ["schema", "boolean-schema", "duplicate", "empty", "missing"]
)
def test_catalog_schema_and_selection_are_explicit(
    preparer, checkout, tmp_path, invalid
):
    root, _, revision, _ = checkout
    output = tmp_path / "catalog.json"
    value = preparer.prepare_catalog(root, revision, "circle_packing_square", output)
    task_id = "circle_packing_square"
    if invalid == "schema":
        value["schema_version"] = 2
    elif invalid == "boolean-schema":
        value["schema_version"] = True
    elif invalid == "duplicate":
        value["tasks"].append(dict(value["tasks"][0]))
    elif invalid == "empty":
        value["tasks"] = []
    else:
        task_id = "not-present"
    output.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(ValueError):
        load_catalog_task(output, task_id)


def test_prepared_catalog_has_no_task_family_whitelist(preparer, checkout, tmp_path):
    root, _, revision, _ = checkout
    output = tmp_path / "catalog.json"
    value = preparer.prepare_catalog(root, revision, "circle_packing_square", output)
    # Fourteen constructed bindings exercise selection only, not official coverage.
    value["tasks"] = [
        dict(value["tasks"][0], id=f"prepared_{index}") for index in range(14)
    ]
    output.write_text(json.dumps(value), encoding="utf-8")
    assert [
        load_catalog_task(output, f"prepared_{index}")["id"] for index in range(14)
    ] == [f"prepared_{index}" for index in range(14)]


def test_runtime_dependencies_use_foreign_roots_and_first_visible_distribution(
    monkeypatch,
):
    import importlib.metadata

    calls = []
    first = "/foreign/primary/lib/python3.12/site-packages"
    second = "/foreign/secondary/lib/python3.12/site-packages"

    def distributions(*, path):
        calls.append(path)
        assert path == [first, second]
        return [
            SimpleNamespace(metadata={"Name": "Candidate-Package"}, version="1.5"),
            SimpleNamespace(metadata={"Name": "candidate_package"}, version="2.5"),
        ]

    monkeypatch.setattr(importlib.metadata, "distributions", distributions)
    identity = {"software_roots": ["/foreign/interpreter", first, second]}
    assert validate_runtime_dependencies(
        {"dependency_requirements": ["candidate_package>=1,<2"]}, identity
    ) == {"candidate_package": "1.5"}
    with pytest.raises(ValueError, match="1.5 does not satisfy"):
        validate_runtime_dependencies(
            {"dependency_requirements": ["candidate_package>=2"]}, identity
        )
    assert calls == [[first, second], [first, second]]
    assert "candidate_package" not in sys.modules


@pytest.mark.parametrize(
    "version,diagnostic",
    [
        (None, "missing required dependency"),
        ("1.5", "does not satisfy"),
        (7, "version must be nonempty text"),
        ("not-a-version", "invalid metadata version"),
    ],
)
def test_runtime_dependency_absence_versions_and_malformed_metadata_fail_closed(
    monkeypatch, version, diagnostic
):
    import importlib.metadata

    def distributions(*, path):
        assert path == ["/different/environment/site-packages"]
        return (
            []
            if version is None
            else [SimpleNamespace(metadata={"Name": "packaging"}, version=version)]
        )

    monkeypatch.setattr(importlib.metadata, "distributions", distributions)
    # packaging is installed in this controller, which must not satisfy this task.
    with pytest.raises(ValueError, match=diagnostic):
        validate_runtime_dependencies(
            {"dependency_requirements": ["packaging>=2"]},
            {"software_roots": ["/different/environment/site-packages"]},
        )


@pytest.mark.parametrize(
    "requirements",
    [
        None,
        "numpy",
        {"numpy": "1"},
        True,
        [None],
        [7],
        [""],
        ["  "],
        ["numpy=>invalid"],
        ["numpy @ https://example.invalid/numpy.whl"],
        ["numpy[unsupported]"],
        ['numpy; python_version>="3"'],
    ],
)
def test_unsupported_dependency_declarations_fail_before_metadata_scan(
    monkeypatch, requirements
):
    import importlib.metadata

    def unexpected(**kwargs):
        raise AssertionError("Invalid declaration caused package discovery")

    monkeypatch.setattr(importlib.metadata, "distributions", unexpected)
    with pytest.raises(ValueError):
        validate_runtime_dependencies(
            {"dependency_requirements": requirements},
            {"software_roots": ["/foreign/site-packages"]},
        )


@pytest.mark.parametrize(
    "identity",
    [
        None,
        {},
        {"software_roots": "site-packages"},
        {"software_roots": []},
        {"software_roots": [None]},
        {"software_roots": ["relative/site-packages"]},
        {"software_roots": ["/foreign/../site-packages"]},
        {"software_roots": ["/foreign/no-candidate-packages"]},
    ],
)
def test_runtime_dependencies_require_explicit_candidate_package_roots(
    monkeypatch, identity
):
    import importlib.metadata

    def unexpected(**kwargs):
        raise AssertionError("Invalid runtime identity caused package discovery")

    monkeypatch.setattr(importlib.metadata, "distributions", unexpected)
    with pytest.raises(ValueError):
        validate_runtime_dependencies({"dependency_requirements": ["numpy"]}, identity)


def test_explicit_stdlib_only_task_needs_no_distribution_scan(monkeypatch):
    import importlib.metadata

    def unexpected(**kwargs):
        raise AssertionError("Stdlib-only task caused package discovery")

    monkeypatch.setattr(importlib.metadata, "distributions", unexpected)
    assert validate_runtime_dependencies({"dependency_requirements": []}, {}) == {}
    with pytest.raises(ValueError, match="dependency_requirements must be a list"):
        validate_runtime_dependencies({}, {})


@pytest.mark.parametrize(
    "concurrency,scorer", [(1, "numeric"), (2, "exact_match"), (2, "evox_native")]
)
def test_evox_configuration_keeps_serial_and_original_scorer_guards(
    concurrency, scorer
):
    errors = EvoXNativeBenchmark.validate_experiment_config(
        SimpleNamespace(max_concurrent=concurrency, scorer_name=scorer)
    )
    assert any("max_concurrent=1" in error for error in errors) is (concurrency != 1)
    assert any("requires scorer 'evox_native'" in error for error in errors) is (
        scorer != "evox_native"
    )
