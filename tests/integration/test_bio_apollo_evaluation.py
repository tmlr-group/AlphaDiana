"""PerturbHD -> Apollo solver -> Diana-owned Bio MCP session -> scorer, on toy data."""

import json
from dataclasses import replace

import pytest

execution = pytest.importorskip("alphaapollo.execution")
if not hasattr(execution, "tool_environment_binding"):
    pytest.skip(
        "requires an Apollo build with execute_problem environment_binding",
        allow_module_level=True,
    )

from alphaapollo.workflows.setup import runtime  # noqa: E402 - optional dependency guards must run first
from alphacore.generation.base import GenerationResponse, ToolCall  # noqa: E402 - optional dependency guards must run first
from alphadiana.benchmarks.bio.score_artifact import (  # noqa: E402 - optional dependency guards must run first
    BioMethod,
    CandidateScore,
    CandidateScores,
)
from alphadiana.benchmarks.perturbhd.benchmark import PerturbHDBenchmark  # noqa: E402 - optional dependency guards must run first
from alphadiana.benchmarks.perturbhd.scorer import PerturbHDScorer  # noqa: E402 - optional dependency guards must run first
from alphadiana.harness.apollo.agent import APOLLO_TOOL_SESSION_IDENTITY  # noqa: E402 - optional dependency guards must run first
from alphadiana.integrations.apollo.adapter import ApolloAgent  # noqa: E402 - optional dependency guards must run first
from alphadiana.testing.bio_pi_fixture import (  # noqa: E402 - optional dependency guards must run first
    APOLLO_METHOD,
    create_fixture,
    tool_session_config,
)


def recipe(tmp_path, *, tools=("state_predict",)):
    return {
        "version": 1,
        "workflow": {
            "version": 1,
            "name": "constructed-apollo-bio-solver",
            "roles": [
                {
                    "id": "solver",
                    "target": "solver",
                    "tools": list(tools),
                    "system_prompt": "Use the granted tool, then answer with JSON.",
                }
            ],
            "steps": [{"id": "solve", "kind": "agent", "role": "solver", "output": True}],
            "entry_step": "solve",
            "transitions": [],
        },
        "dataset": {"path": "never-read.jsonl", "format": "jsonl", "input_key": "q", "id_key": "id"},
        "runtimes": {
            "solver": {
                "type": "alphaapollo",
                "options": {
                    "backend": {"type": "fake", "options": {"text": None}},
                    "model": "constructed-model",
                    "sampling": {"temperature": 0, "max_tokens": 64},
                    "max_turns": 3,
                },
            }
        },
        "verifiers": {},
        "environment": {
            "type": "provided",
            "options": {"identity": dict(APOLLO_TOOL_SESSION_IDENTITY)},
        },
        "output": {"directory": str(tmp_path / "unused-output"), "format": "jsonl"},
    }


def answer(fixture):
    public = fixture["public"]
    return CandidateScores(
        task_digest=public.digest,
        candidate_ids=public.candidate_ids,
        target_ids=public.target_ids,
        method=BioMethod(**APOLLO_METHOD),
        scores=tuple(
            CandidateScore(pert=c, pheno=t, hit_score=fixture["effects"][c])
            for c, t in public.evaluation_index
        ),
    ).model_dump_json()


@pytest.fixture
def apollo_task(tmp_path, monkeypatch):
    fixture = create_fixture(tmp_path / "fixture", agent_method=APOLLO_METHOD)
    benchmark = PerturbHDBenchmark()
    task = benchmark.load_tasks({"manifest": fixture["manifest"]})[0]
    requests = []

    def generate(backend, batch):
        responses = []
        for request in batch:
            requests.append(request)
            first = len(requests) == 1
            if not first:
                observed = [m for m in request.messages if m["role"] == "tool"]
                content = observed[-1]["content"] if observed else ""
                assert "effects" in content and "GENE_D" in content
                assert "truncated" not in content
            responses.append(
                GenerationResponse(
                    request_id=request.request_id,
                    group_id=request.group_id,
                    sample_id=request.sample_id,
                    content="" if first else answer(fixture),
                    tool_calls=(
                        ToolCall(
                            "predict-1",
                            "state_predict",
                            json.dumps({"candidate_ids": list(fixture["public"].candidate_ids)}),
                        ),
                    )
                    if first
                    else (),
                    finish_reason="tool_calls" if first else "stop",
                )
            )
        return responses

    monkeypatch.setattr(runtime._FakeBackend, "generate_batch", generate)
    return fixture, task, benchmark.public_task(task), requests


def adapter(tmp_path, fixture, **extra):
    path = tmp_path / "solver.json"
    path.write_text(json.dumps(recipe(tmp_path)))
    agent = ApolloAgent()
    agent.setup({"config_path": path, "output_root": tmp_path / "solver", **extra})
    return agent


def test_apollo_answer_through_the_task_session_is_scored(tmp_path, apollo_task):
    fixture, task, public, requests = apollo_task
    agent = adapter(
        tmp_path, fixture, tool_session=tool_session_config(fixture, max_calls=3)
    )
    try:
        response = agent.solve(public)
    finally:
        agent.teardown()
    receipt = response.metadata["mcp_tool_session"]
    assert receipt["status"] == "closed" and receipt["client_ready"] is True
    assert receipt["client"] == "execution-api.v1"
    assert receipt["tool_ids"] == ["state_predict"]
    assert receipt["successful_calls"] == receipt["actual_calls"] == 1
    assert len(requests) == 2 and response.metadata["tool_calls"] == 1
    calls = (fixture["root"] / "predictor-calls.jsonl").read_text().splitlines()
    assert len(calls) == 1
    scorer = PerturbHDScorer()
    scorer.setup({"allow_constructed_fixtures": True})
    score = scorer.score(task, response)
    assert score.score is not None and score.correct is None

    # The same answer without the session receipt is not admissible.
    bare = replace(response, metadata={k: v for k, v in response.metadata.items() if k != "mcp_tool_session"})
    with pytest.raises(ValueError, match="MCP session"):
        scorer.score(task, bare)


def test_grants_and_tool_session_must_be_supplied_together(tmp_path, apollo_task):
    fixture, _, public, requests = apollo_task
    agent = adapter(tmp_path, fixture)
    with pytest.raises(ValueError, match="supplied together"):
        agent.solve(public)
    agent.teardown()
    assert not requests


def test_tool_session_rejects_native_tools(tmp_path, apollo_task):
    fixture = apollo_task[0]
    session = tool_session_config(fixture)
    session["native_tools"] = ["read"]
    with pytest.raises(ValueError, match="granted MCP tools"):
        adapter(tmp_path, fixture, tool_session=session)


def test_client_registration_must_match_the_provider_catalog(tmp_path, apollo_task):
    from alphadiana.harness.pi.tool_session import TaskToolSession, ToolSessionError

    fixture = apollo_task[0]
    with TaskToolSession(
        tool_session_config(fixture), task_id="t", tool_ids=["state_predict"]
    ) as session:
        changed = session.catalog()
        changed[0]["description"] += " (edited)"
        with pytest.raises(ToolSessionError):
            session.register_client(["state_predict"], changed, client="test")
        assert session.receipt()["client_ready"] is False


def test_in_process_session_opens_no_endpoint(tmp_path, apollo_task):
    from alphadiana.harness.pi.tool_session import TaskToolSession

    fixture = apollo_task[0]
    with TaskToolSession(
        tool_session_config(fixture),
        task_id="t",
        tool_ids=["state_predict"],
        endpoint=False,
        remaining_timeout=60,
    ) as session:
        assert session._http is None
        with pytest.raises(RuntimeError, match="no HTTP endpoint"):
            session.stage(tmp_path)
        session.register_client(["state_predict"], session.catalog(), client="test")
    assert session.receipt()["status"] == "closed"


def test_changed_recipe_or_tool_session_blocks_score_reuse(tmp_path, apollo_task):
    from types import SimpleNamespace

    import alphadiana as ad
    from alphadiana.benchmarks.perturbhd.resume import validate_perturbhd_resume

    fixture = apollo_task[0]
    recipe_path = tmp_path / "solver.json"
    recipe_path.write_text(json.dumps(recipe(tmp_path)))
    agent_config = {
        "config_path": str(recipe_path),
        "output_root": str(tmp_path / "solver"),
        "tool_session": tool_session_config(fixture, max_calls=3),
    }
    ad.runner(
        output_dir=str(tmp_path / "results"),
        run_id="apollo-resume",
        max_concurrent=1,
        num_samples=1,
        task_retries=0,
        strict_report=True,
    ).compute(
        data=ad.dataset("perturbhd", manifest=fixture["manifest"]),
        agent=ad.agent("apollo", version="execution-api.v1", **agent_config),
        scorer=ad.scorer.create("perturbhd", allow_constructed_fixtures=True),
    )

    def resume_errors(config):
        return validate_perturbhd_resume(
            SimpleNamespace(
                output_dir=str(tmp_path / "results"),
                run_id="apollo-resume",
                scorer_name="perturbhd",
                benchmark_config={"manifest": fixture["manifest"]},
                agent_name="apollo",
                agent_version="execution-api.v1",
                agent_config=config,
                metadata={},
            )
        )

    assert resume_errors(agent_config) == []
    changed_session = dict(agent_config, tool_session=tool_session_config(fixture, max_calls=4))
    assert any("Apollo recipe or tool" in e for e in resume_errors(changed_session))
    raw = recipe(tmp_path)
    raw["workflow"]["roles"][0]["system_prompt"] += " Changed."
    recipe_path.write_text(json.dumps(raw))
    assert any("Apollo recipe or tool" in e for e in resume_errors(agent_config))

    agent = adapter(tmp_path, fixture, tool_session=tool_session_config(fixture))
    with pytest.raises(ValueError, match="new run_id"):
        agent.validate_resume({}, has_results=True)
    agent.teardown()

    # Without the Apollo package the identity cannot be computed: a clear error.
    from alphadiana.harness.apollo.agent import ApolloAgent

    def missing(*args, **kwargs):
        raise ImportError("No module named 'alphaapollo'")

    original = ApolloAgent.__dict__["configuration_identity"]
    ApolloAgent.configuration_identity = staticmethod(missing)
    try:
        assert any("installed alphaapollo" in e for e in resume_errors(agent_config))
    finally:
        ApolloAgent.configuration_identity = original


def test_composed_recipe_changes_block_score_reuse(tmp_path, apollo_task, monkeypatch):
    """A model chosen through ${oc.env:...} or a Hydra defaults file is identity."""
    import yaml

    from alphadiana.harness.apollo.agent import ApolloAgent

    fixture = apollo_task[0]
    raw = recipe(tmp_path)
    solver = raw["runtimes"].pop("solver")
    solver["options"]["model"] = "${oc.env:APOLLO_BIO_MODEL,model-a}"
    (tmp_path / "solver_runtime.yaml").write_text(yaml.safe_dump(solver))
    raw["defaults"] = ["solver_runtime@runtimes.solver", "_self_"]
    recipe_path = tmp_path / "composed.yaml"
    recipe_path.write_text(yaml.safe_dump(raw))
    config = {
        "config_path": str(recipe_path),
        "output_root": str(tmp_path / "solver"),
        "tool_session": tool_session_config(fixture),
    }

    from types import SimpleNamespace

    import alphadiana as ad
    from alphadiana.benchmarks.perturbhd.resume import validate_perturbhd_resume

    monkeypatch.setenv("APOLLO_BIO_MODEL", "model-a")
    first = ApolloAgent.configuration_identity(config)
    ad.runner(
        output_dir=str(tmp_path / "results"),
        run_id="apollo-composed",
        max_concurrent=1,
        num_samples=1,
        task_retries=0,
        strict_report=True,
    ).compute(
        data=ad.dataset("perturbhd", manifest=fixture["manifest"]),
        agent=ad.agent("apollo", version="execution-api.v1", **config),
        scorer=ad.scorer.create("perturbhd", allow_constructed_fixtures=True),
    )

    def resume_errors():
        return validate_perturbhd_resume(
            SimpleNamespace(
                output_dir=str(tmp_path / "results"),
                run_id="apollo-composed",
                scorer_name="perturbhd",
                benchmark_config={"manifest": fixture["manifest"]},
                agent_name="apollo",
                agent_version="execution-api.v1",
                agent_config=config,
                metadata={},
            )
        )

    assert resume_errors() == []
    monkeypatch.setenv("APOLLO_BIO_MODEL", "model-b")
    assert any("Apollo recipe or tool" in e for e in resume_errors())

    monkeypatch.setenv("APOLLO_BIO_MODEL", "model-a")
    assert resume_errors() == []
    solver["options"]["max_turns"] = 4
    (tmp_path / "solver_runtime.yaml").write_text(yaml.safe_dump(solver))
    assert any("Apollo recipe or tool" in e for e in resume_errors())
    changed = ApolloAgent.configuration_identity(config)
    assert changed != first and changed["recipe_sha256"] == first["recipe_sha256"]


def test_identity_binds_the_model_endpoint_and_the_setup_recipe(
    tmp_path, apollo_task, monkeypatch
):
    import yaml

    import alphaapollo.execution as execution
    from alphadiana.harness.apollo.agent import ApolloAgent

    apollo_task[0]
    raw = recipe(tmp_path)
    raw["defaults"] = ["_self_"]
    raw["runtimes"]["solver"]["options"]["backend"] = {
        "type": "openai_compatible",
        "options": {
            "base_url": "${oc.env:OPENAI_BASE_URL}",
            "api_key": "${oc.env:OPENAI_API_KEY,EMPTY}",
            "max_retries": 0,
            "timeout": 5,
            "return_token_ids": False,
            "max_concurrency": 1,
        },
    }
    path = tmp_path / "endpoint.yaml"
    path.write_text(yaml.safe_dump(raw))
    config = {"config_path": str(path), "output_root": str(tmp_path / "solver")}

    def identity(base_url, key="k1"):
        monkeypatch.setenv("OPENAI_BASE_URL", base_url)
        monkeypatch.setenv("OPENAI_API_KEY", key)
        return ApolloAgent.configuration_identity(config)

    first = identity("http://gateway-a:9000/v1")
    assert first["model_endpoints"] == {"solver": "http://gateway-a:9000/v1"}
    assert "k1" not in repr(first)
    # Same endpoint: credentials, case, trailing slash and user info do not matter.
    assert identity("http://gateway-a:9000/v1", key="k2") == first
    assert identity("HTTP://user:pw@Gateway-A:9000/v1/") == first
    # Another endpoint with the same model name is a different method.
    assert identity("http://gateway-b:9000/v1") != first
    assert identity("http://gateway-a:9001/v1") != first

    # setup() binds the recipe it composed; it does not load it a second time.
    calls = []
    original = execution.load_run_config

    def counting(*args, **kwargs):
        calls.append(args)
        return original(*args, **kwargs)

    monkeypatch.setenv("OPENAI_BASE_URL", "http://gateway-a:9000/v1")
    monkeypatch.setattr(execution, "load_run_config", counting)
    agent = ApolloAgent()
    agent.setup(config)
    try:
        assert len(calls) == 1
        assert agent.execution_identity() == first
    finally:
        agent.teardown()


@pytest.mark.parametrize("base_url", ["http://gateway:abc/v1", "http://gateway:99999/v1"])
def test_an_invalid_endpoint_port_names_the_runtime(tmp_path, base_url, monkeypatch):
    import yaml

    from alphadiana.harness.apollo.agent import ApolloAgent

    raw = recipe(tmp_path)
    raw["defaults"] = ["_self_"]
    raw["runtimes"]["solver"]["options"]["backend"] = {
        "type": "openai_compatible",
        "options": {"base_url": "${oc.env:OPENAI_BASE_URL}", "api_key": "EMPTY"},
    }
    path = tmp_path / "bad-endpoint.yaml"
    path.write_text(yaml.safe_dump(raw))
    monkeypatch.setenv("OPENAI_BASE_URL", base_url)
    with pytest.raises(ValueError, match="runtime 'solver' has an invalid base_url"):
        ApolloAgent.configuration_identity(
            {"config_path": str(path), "output_root": str(tmp_path / "solver")}
        )
