"""Run the pinned HotPotQA prompt evaluator in a private credential scope."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_CHILD = """
import importlib.util
import json
import sys
from pathlib import Path

source, task_dir = map(Path, sys.argv[1:3])
sys.path.insert(0, str(source))
module_path = task_dir / "evaluator.py"
spec = importlib.util.spec_from_file_location("sky_hotpot_evaluator", module_path)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
result = module.evaluate(str(task_dir / "candidate.txt"))
(task_dir / "result.json").write_text(
    json.dumps({"metrics": result.metrics, "artifacts": result.artifacts}, allow_nan=False),
    encoding="utf-8",
)
"""


def score_prompt(
    repository: Path,
    evaluator: Path,
    *,
    prompt: str,
    index_root: Path,
    hf_home: Path,
    api_key: str,
    api_base: str | None,
    timeout: int,
) -> tuple[dict, dict]:
    retriever = index_root / "bm25s_retriever"
    corpus = index_root / "wiki.abstracts.2017.jsonl"
    if not retriever.is_dir() or not corpus.is_file() or not hf_home.is_dir():
        raise ValueError("HotPotQA requires the staged BM25 index, corpus, and Hugging Face cache")
    env = {
        **os.environ,
        "OPENAI_API_KEY": api_key,
        "OPENAI_API_BASE": api_base or "https://api.openai.com/v1",
        "HF_HOME": str(hf_home),
        "HF_HUB_OFFLINE": "1",
        "HF_DATASETS_OFFLINE": "1",
    }
    with tempfile.TemporaryDirectory(prefix="diana-hotpot-") as scratch:
        task_dir = Path(scratch)
        shutil.copyfile(evaluator, task_dir / "evaluator.py")
        (task_dir / "bm25s_retriever").symlink_to(retriever, target_is_directory=True)
        (task_dir / "wiki.abstracts.2017.jsonl").symlink_to(corpus)
        (task_dir / "candidate.txt").write_text(prompt, encoding="utf-8")
        process = subprocess.run(
            [sys.executable, "-I", "-B", "-c", _CHILD, str(repository), str(task_dir)],
            cwd=task_dir,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=timeout,
        )
        result_path = task_dir / "result.json"
        if process.returncode or not result_path.is_file():
            raise RuntimeError(f"Pinned HotPotQA evaluator failed (exit {process.returncode})")
        result = json.loads(result_path.read_text(encoding="utf-8"))
        return result["metrics"], result["artifacts"]
