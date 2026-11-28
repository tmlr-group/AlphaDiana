from __future__ import annotations

import base64
import subprocess
from types import SimpleNamespace

import pytest

from alphadiana.benchmarks.skydiscover.problems import EvoXProblemsBenchmark, EvoXProblemsScorer


@pytest.fixture
def image_task(tmp_path):
    directory = tmp_path / "benchmarks" / "image_gen" / "sky_festival"
    directory.mkdir(parents=True)
    (directory / "config.yaml").write_text(
        "language: image\nprompt:\n  system_message: Draw a sky festival.\n"
    )
    (directory / "evaluator.py").write_text(
        "SYSTEM_PROMPT = 'Strict judge'\nRUBRIC_PROMPT = 'Score a sky festival'\n"
        "CATEGORY_MAXES = {'composition': 100}\n"
    )
    for command in (
        ["init", "-q"],
        ["add", "."],
        [
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "user.name=Test",
            "commit",
            "-qm",
            "Image benchmark fixture",
        ],
    ):
        subprocess.run(["git", *command], cwd=tmp_path, check=True)
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, text=True
    ).strip()
    (task,) = EvoXProblemsBenchmark().load_tasks(
        {
            "repository_path": str(tmp_path),
            "revision": revision,
            "problems": [{"path": "benchmarks/image_gen/sky_festival"}],
        }
    )
    return task


def test_image_scoring_uses_original_rubric_and_does_not_require_a_gpu(monkeypatch, image_task):
    import openai

    image = base64.b64encode(b"\x89PNG\r\n\x1a\nimage").decode()

    def generate(**params):
        assert params["input"] == "Draw the floating celebration."
        assert params["instructions"] == "Draw a sky festival."
        return SimpleNamespace(
            model="generator",
            output=[SimpleNamespace(type="image_generation_call", result=image)],
        )

    def judge(**params):
        assert params["messages"][0]["content"] == "Strict judge"
        assert params["messages"][1]["content"][1]["text"] == "Score a sky festival"
        assert params["messages"][1]["content"][0]["image_url"]["url"].endswith(image)
        return SimpleNamespace(
            model="judge",
            choices=[SimpleNamespace(message=SimpleNamespace(content='{"composition":75}'))],
        )

    class Client:
        def __init__(self, **params):
            assert params["api_key"] == "scorer-key"
            self.responses = SimpleNamespace(create=generate)
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=judge))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(openai, "OpenAI", Client)
    scorer = EvoXProblemsScorer()
    scorer.setup({"sky_festival": {}, "api_key": "scorer-key"})
    result = scorer.score(image_task, SimpleNamespace(answer="Draw the floating celebration."))
    assert result.score == 0.75
    assert len(result.metadata["image_sha256"]) == 64


def test_hotpot_uses_private_evaluator_process(tmp_path):
    from alphadiana.benchmarks.skydiscover._problems.hotpot import score_prompt

    assets = tmp_path / "assets"
    (assets / "bm25s_retriever").mkdir(parents=True)
    (assets / "wiki.abstracts.2017.jsonl").write_text("{}")
    evaluator = tmp_path / "evaluator.py"
    evaluator.write_text(
        "import os\nfrom pathlib import Path\nfrom types import SimpleNamespace\n"
        "def evaluate(candidate):\n"
        "    assert os.environ['OPENAI_API_KEY'] == 'scorer-key'\n"
        "    assert os.environ['HF_HUB_OFFLINE'] == '1'\n"
        "    assert Path(candidate).read_text() == 'literal prompt'\n"
        "    assert Path(__file__).with_name('wiki.abstracts.2017.jsonl').read_text() == '{}'\n"
        "    return SimpleNamespace(metrics={'combined_score': 0.6}, artifacts={})\n"
    )
    metrics, artifacts = score_prompt(
        tmp_path,
        evaluator,
        prompt="literal prompt",
        index_root=assets,
        hf_home=tmp_path,
        api_key="scorer-key",
        api_base=None,
        timeout=10,
    )
    assert (metrics, artifacts) == ({"combined_score": 0.6}, {})
