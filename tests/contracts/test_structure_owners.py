"""Canonical owners, removed namespaces, reflection and dependency direction."""

import ast
import importlib
import pickle
import subprocess
import sys
from importlib.util import resolve_name
from pathlib import Path

import pytest

REMOVED = (
    "alphadiana.data_preprocess.research",
    "alphadiana.harness.studio_generation",
    "alphadiana.harness.sweagent_evidence",
    "alphadiana.harness.proxies.preservation",
    "alphadiana.integrations.apollo._robotics",
    "alphadiana.integrations.apollo.robotics_gate",
    "alphadiana.integrations.apollo.robotics_slots",
    "alphadiana.integrations.apollo.robodojo_layouts",
    "alphadiana.engine", "alphadiana.dashboard", "alphadiana.cli",
    "alphadiana.harness._internal", "alphadiana.harness.environments",
    "alphadiana.workflows.components", "alphadiana.workflows.observations",
    "alphadiana.analysis.scripts", "alphadiana._cli_compat",
)


@pytest.mark.parametrize("name", REMOVED)
def test_removed_namespace_fails_explicitly(name):
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(name)
    assert name not in sys.modules


@pytest.mark.parametrize("name", [
    "harness.studio.agent", "harness.studio.generation",
    "harness.sweagent.agent", "harness.sweagent.evidence",
    "harness.capture.records", "harness.capture.endpoint", "harness.capture.producer",
    "harness.capture.legacy_batches", "harness._native.configuration",
    "harness._native.invocation", "harness._native.evidence", "harness._native.process",
    "harness._native.container_runtime", "harness.apollo.agent",
    "workflows.setup.components", "measurement.observations",
])
def test_canonical_module_does_not_register_legacy_alias(name):
    module = importlib.import_module("alphadiana." + name)
    assert module.__name__ == "alphadiana." + name
    assert not any(old in sys.modules for old in REMOVED)


def test_canonical_pickle_names_and_public_capture():
    from alphadiana.harness.capture import TrainingCapture
    from alphadiana.harness.capture.records import PolicyIdentity
    from alphadiana.integrations.apollo import ApolloAgent

    from alphadiana.harness.apollo import ApolloAgent as CanonicalApolloAgent
    from alphadiana.harness.apollo import agent
    from alphadiana.integrations.apollo import adapter

    assert CanonicalApolloAgent is ApolloAgent
    assert adapter is agent
    assert pickle.loads(b"calphadiana.integrations.apollo.adapter\nApolloAgent\n.") is ApolloAgent
    assert agent.__file__.endswith("harness/apollo/agent.py")
    assert ApolloAgent.__module__ == "alphadiana.integrations.apollo.adapter"
    assert TrainingCapture.__module__ == "alphadiana.harness.capture.records"
    value = PolicyIdentity("a" * 64, "b" * 64, "c" * 64)
    restored = pickle.loads(pickle.dumps(value))
    assert type(restored) is PolicyIdentity and restored == value


def test_registration_is_owned_below_workflow_composition(monkeypatch):
    from alphadiana.harness.registry import AgentRegistry, register_agent
    from alphadiana.workflows.setup import components

    assert AgentRegistry is components.AgentRegistry
    marker = type("Subject", (), {})
    monkeypatch.setitem(AgentRegistry._registry, "layout-test", marker)
    assert components.AgentRegistry.get("layout-test") is marker
    assert register_agent.__globals__["AgentRegistry"] is AgentRegistry
    assert AgentRegistry.register.__code__.co_filename.endswith("harness/registry.py")


def test_cold_optional_adapter_and_public_capture_reflection():
    code = '''import inspect,typing,pickle,sys
import alphadiana.integrations.apollo
assert 'alphaapollo' not in sys.modules
from alphadiana.integrations.apollo import ApolloAgent
assert 'alphaapollo' not in sys.modules
from alphadiana.harness.capture import TrainingCapture
from alphadiana.harness.capture.records import PolicyIdentity
assert inspect.getfile(TrainingCapture).endswith('harness/capture/records.py')
assert typing.get_type_hints(TrainingCapture)['policy'] is PolicyIdentity
assert pickle.loads(pickle.dumps(TrainingCapture)) is TrainingCapture
assert 'alphadiana.harness._internal' not in sys.modules
'''
    subprocess.run([sys.executable, "-B", "-c", code], check=True, timeout=20)


def test_cold_capability_registry_has_canonical_pickle_owner():
    code = '''import inspect,pickle,sys
from alphadiana.harness.registry import AgentRegistry
assert inspect.getfile(AgentRegistry).endswith('harness/registry.py')
assert 'alphadiana.workflows.setup.components' not in sys.modules
assert pickle.loads(pickle.dumps(AgentRegistry)) is AgentRegistry
try:
    pickle.loads(b'calphadiana.workflows.components\\nAgentRegistry\\n.')
except ModuleNotFoundError:
    pass
else:
    raise AssertionError('Removed pickle path silently redirected')
'''
    subprocess.run([sys.executable, "-B", "-c", code], check=True, timeout=20)


def test_capabilities_do_not_import_runtime_workflow_composition():
    root = Path(__file__).parents[2] / "alphadiana"
    for owner in ("harness", "scorer", "measurement", "results", "benchmarks", "data_preprocess", "analysis"):
        for path in (root / owner).rglob("*.py"):
            if "skills" in path.parts:
                continue
            tree = ast.parse(path.read_text())
            # Configuration annotations may describe a composition input without
            # importing its owner at runtime. Actual composition imports may not.
            for node in ast.walk(tree):
                if isinstance(node, ast.If) and isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING":
                    node.body = []
            for node in ast.walk(tree):
                names = ([node.module or ""] if isinstance(node, ast.ImportFrom) else
                         [item.name for item in node.names] if isinstance(node, ast.Import) else [])
                for name in names:
                    assert not name.startswith(("alphadiana.workflows", "alphadiana.services", "alphadiana.evaluation_service")), (path, name)


def test_concrete_rescore_never_loads_workflow_or_subject_composition(tmp_path):
    code = '''import importlib.abc,json,sys
from pathlib import Path
class Guard(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith(('alphadiana.workflows', 'alphadiana.services', 'alphadiana.evaluation_service',
                                'alphadiana.harness.direct_llm', 'alphadiana.harness.sandboxes')):
            raise AssertionError('Unexpected composition import: ' + fullname)
sys.meta_path.insert(0, Guard())
from alphadiana.results.artifacts import Artifacts
from alphadiana.scorer.numeric import NumericScorer
path = Path(sys.argv[1]) / 'source.jsonl'
path.write_text(json.dumps({'task_id':'t','problem':'1+1','ground_truth':'2','expected':'2','predicted':'2','sample_index':0,'score':1,'correct':True})+'\\n')
original = path.read_bytes()
result = Artifacts(path).rescore(NumericScorer())
assert result.records()[0]['correct'] is True
assert path.read_bytes() == original
'''
    subprocess.run([sys.executable, '-B', '-c', code, str(tmp_path)], check=True, timeout=20)


def test_public_review_exports_use_the_saved_review_owner():
    from alphadiana import review
    from alphadiana.results import review as saved_review

    assert review.ReviewWorkspace is saved_review.ReviewWorkspace
    assert review.ReviewConflict is saved_review.ReviewConflict


def test_legacy_bio_import_loads_the_canonical_contract():
    from alphadiana.bio.knowledge_graph import KnowledgeGraphSnapshot as LegacySnapshot

    from alphadiana.benchmarks.bio.knowledge_graph import KnowledgeGraphSnapshot

    assert LegacySnapshot is KnowledgeGraphSnapshot
    namespace = importlib.import_module("alphadiana.bio")
    assert any(
        Path(path).parts[-2:] == ("_diana", "bio")
        for path in namespace.__path__
    )


@pytest.mark.parametrize(("name", "owner"), (
    ("apollo_artifact", "results.bio.locked_run"),
    ("celloracle_artifact", "harness.direct_bio.celloracle_artifact"),
    ("content", "benchmarks.bio.content"),
    ("gears_artifact", "harness.direct_bio.gears_artifact"),
    ("gwas_prior", "harness.direct_bio.gwas_prior"),
    ("manifest", "benchmarks.bio.manifest"),
    ("materialization", "results.bio.materialization"),
))
def test_main_legacy_bio_module_aliases(name, owner):
    old = importlib.import_module(f"alphadiana.bio.{name}")
    assert old is importlib.import_module(f"alphadiana.{owner}")
    if name == "manifest":
        assert pickle.loads(b"calphadiana.bio.manifest\nBioManifest\n.") is old.BioManifest


def test_apollo_bio_importer_keeps_its_historical_module_identity():
    owner = importlib.import_module("alphadiana.results.bio.locked_run")
    old = importlib.import_module("alphadiana.integrations.apollo.bio_artifact")
    assert old is owner
    assert pickle.loads(
        b"calphadiana.integrations.apollo.bio_artifact\nimport_apollo_run\n."
    ) is owner.import_apollo_run


def test_legacy_bio_is_discoverable_before_importing_diana():
    code = """
from importlib.util import find_spec
import sys
assert find_spec('alphadiana.bio') is not None
assert 'alphadiana.bio' not in sys.modules
assert 'alphadiana.services' not in sys.modules
"""
    subprocess.run([sys.executable, "-B", "-c", code], check=True, timeout=20)


def test_saved_review_does_not_depend_on_research_operations():
    owner = Path(__file__).parents[2] / "alphadiana" / "results" / "review"
    research_modules = ("alphadiana.services.research", "alphadiana.research")
    violations = []
    for path in sorted(owner.rglob("*.py")):
        package = ".".join(("alphadiana", "results", "review", *path.relative_to(owner).parts[:-1]))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                module = resolve_name("." * node.level + (node.module or ""), package)
                names = [module, *(f"{module}.{alias.name}" for alias in node.names)]
            else:
                continue
            for name in names:
                if any(name == module or name.startswith(f"{module}.") for module in research_modules):
                    violations.append(f"{path.name}:{node.lineno}: {name}")
    assert not violations, (
        "Keep shared review state in alphadiana.results.review; "
        "research operations consume it. " + ", ".join(violations)
    )


@pytest.mark.parametrize("module", [
    "alphadiana.harness.terminus2.evidence",
    "alphadiana.harness.pi.harbor_evidence",
    "alphadiana.harness.sweagent.evidence",
])
def test_saved_native_readers_do_not_load_runtime_or_analysis(module):
    code = """
import importlib
import importlib.abc
import sys

class Guard(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith((
            "harbor", "sweagent", "alphadiana.analysis",
            "alphadiana.workflows", "alphadiana.harness._native",
            "alphadiana.harness.terminus2.agent", "alphadiana.harness.pi.harbor",
            "alphadiana.harness.sweagent.agent",
        )) and fullname != "alphadiana.harness.pi.harbor_evidence":
            raise AssertionError("Saved reader loaded runtime: " + fullname)

sys.meta_path.insert(0, Guard())
importlib.import_module(sys.argv[1])
"""
    subprocess.run([sys.executable, "-I", "-B", "-c", code, module],
                   check=True, timeout=20)


@pytest.mark.parametrize(("public_module", "owner", "name"), (
    ("alphadiana.data_preprocess.prepare_aime", "alphadiana.data_preprocess.math.aime", "prepare"),
    ("alphadiana.harness.studio", "alphadiana.harness.studio.agent", "StudioAgent"),
    ("alphadiana.harness.sweagent", "alphadiana.harness.sweagent.agent", "SWEAgent"),
    ("alphadiana.harness.sweagent", "alphadiana.harness.sweagent.agent", "SWEAgentRuntimeError"),
    ("alphadiana.harness.sweagent", "alphadiana.harness.sweagent.agent", "project_sweagent_history"),
))
def test_grouped_subjects_and_aime_preserve_public_objects(public_module, owner, name):
    canonical = getattr(importlib.import_module(owner), name)
    assert getattr(importlib.import_module(public_module), name) is canonical
    historical = f"c{public_module}\n{name}\n.".encode()
    assert pickle.loads(historical) is canonical
    assert pickle.loads(pickle.dumps(canonical)) is canonical


def test_studio_generation_does_not_import_its_subject_or_workspace():
    code = """
import importlib.abc
import sys

class Guard(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith((
            "alphadiana.harness.studio.agent", "alphadiana.services",
            "alphadiana.workflows",
        )):
            raise AssertionError("Generation loaded composition: " + fullname)

sys.meta_path.insert(0, Guard())
from alphadiana.harness.studio.generation import budget
assert callable(budget)
"""
    subprocess.run([sys.executable, "-I", "-B", "-c", code], check=True, timeout=20)
