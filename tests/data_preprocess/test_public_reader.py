"""Public SDK imports and file access stay independent of private evaluation."""

import json
import subprocess
import sys

import pytest

from alphadiana.data_preprocess import read_public_prepared
from alphadiana.data_preprocess.prepare_aime import prepare


def test_public_reader_never_needs_private_files(tmp_path):
    source = tmp_path / "source.jsonl"
    source.write_text(json.dumps({"id": "a", "problem": "What is 2 + 2?", "answer": 4}) + "\n")
    prepared = prepare(
        data_source=str(source), dataset_name="fixture", output_root=tmp_path / "data",
        output_format="jsonl",
    )
    for private in prepared.private_splits.values():
        private.unlink()
    public = read_public_prepared("fixture", root=tmp_path / "data")
    assert public[0]["statement"] == "What is 2 + 2?"
    assert not {"answer", "grader_id", "extra", "env_payload"} & public[0].keys()
    prepared.public_splits["train"].write_text("{}\n")
    with pytest.raises(ValueError, match="digest mismatch"):
        read_public_prepared("fixture", root=tmp_path / "data")


def test_public_sdk_does_not_import_evaluation_or_optional_runtimes():
    code = """
import sys
from alphadiana.data_preprocess import read_public_prepared
from alphadiana.data_preprocess import prepare_deep_search, prepare_deep_research, prepare_deep_research_datasets
from alphadiana.data_preprocess.math import prepare, ale_bench, algotune
from alphadiana.data_preprocess.math.horizon_math import problem, qualification
assert not any(name.startswith((
    'alphadiana.scorer', 'alphadiana.benchmarks', 'alphadiana.harness',
    'alphadiana.engine', 'alphaapollo', 'alphahebe', 'datasets', 'pyarrow',
)) for name in sys.modules), sorted(sys.modules)
"""
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
