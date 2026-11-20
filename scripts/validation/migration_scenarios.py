"""Exercise Diana and Core entry points in one installed environment."""

import importlib
import json
import shutil
import subprocess
import sys
import sysconfig
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

from alphadiana.benchmarks import base as benchmark
from alphadiana.harness import base as harness
from alphadiana.results import artifacts, store
from alphadiana.scorer import numeric
from alphacore_gui.evaluation import app
from fastapi import testclient

RUBRICS = "/api/research/rubrics"
DATABASE = Path(".research-workspace") / "review.sqlite3"
DEFINITION = {
    "name": "Migration review",
    "version": "1",
    "dimensions": [
        {"name": "valid", "type": "boolean", "description": "Valid comparison"}
    ],
}


def require(condition: bool, message: str) -> None:
    """Fail this scenario even if the interpreter runs with assertions disabled."""
    if not condition:
        raise ValueError(message)


def installation() -> dict:
    """Identify the modules actually imported from this environment's install."""
    site_packages = Path(sysconfig.get_path("purelib")).resolve()
    prefix = Path(sys.prefix).resolve()
    require(sys.prefix != sys.base_prefix, "Run from an isolated Python environment")
    modules = {}
    for name in (
        "alphadiana",
        "alphadiana.command_api",
        "alphadiana.evaluation_service.api",
        "alphacore",
        "alphacore_cli.evaluation.commands",
        "alphacore_gui.evaluation.providers",
    ):
        origin = Path(importlib.import_module(name).__file__).resolve()
        require(origin.is_relative_to(site_packages), f"{name} loaded from {origin}")
        modules[name] = str(origin)
    return {
        "prefix": str(prefix),
        "modules": modules,
        "diana": metadata.version("alphadiana"),
        "core": {
            name: metadata.version(name)
            for name in ("alphacore", "alphacore-cli", "alphacore-gui")
        },
    }


def timeout_outcome(directory: Path) -> dict:
    """Write the historical retry-log case and read it through the public reader."""
    results = store.ResultStore(
        str(directory), "retry", run_metadata={"benchmark_name": "ale_bench"}
    )
    task = benchmark.BenchmarkTask(task_id="retry", problem="p", ground_truth="g")
    payload = {
        "native_partial_response": {
            "response_json": {
                "native_events": [{"type": "llm/retry", "error": "request timed out"}]
            }
        }
    }
    results.append_error(
        task,
        error={
            "error_type": "native_harness_protocol",
            "error": "The solver did not complete its protocol",
        },
        response=harness.AgentResponse(answer=None, response_json=payload),
    )
    (row,) = artifacts.Artifacts(results.path).records()
    require(row["response_json"] == payload, "The retry evidence was lost")
    return {key: row[key] for key in ("score_status", "score", "correct")}


def read_json(path: Path):
    """Read the actual emitted JSON without accepting non-finite numbers."""
    def reject_constant(value: str):
        raise ValueError(f"{path.name}: invalid JSON constant {value}")

    return json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_constant)


def saved_run(root: Path) -> dict:
    """Rescore a saved run and follow the installed CLI's export receipt."""
    source = root / "source.jsonl"
    rows = [
        {
            "task_id": key, "problem": "1+1", "ground_truth": "2",
            "expected": "2", "predicted": answer, "sample_index": 0,
            "score": score, "correct": bool(score),
        }
        for key, answer, score in (("a", "2", 1), ("b", "9", 0))
    ]
    source.write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    original = source.read_bytes()
    before = datetime.now(timezone.utc)
    derived = artifacts.Artifacts(source).rescore(
        numeric.NumericScorer(), output=root / "rescored.jsonl"
    )
    after = datetime.now(timezone.utc)
    report_dir = root / "report"
    command = [
        sys.executable, "-I", "-B", "-c",
        "from alphacore_cli.evaluation import commands; commands.main()",
        "analyzer", str(derived.path), "--formats", "svg",
        "--output-dir", str(report_dir),
    ]
    with (root / "cli.log").open("w", encoding="utf-8") as log:
        result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False,
                                timeout=90)
    require(result.returncode == 0, "Installed Core analyzer failed. See cli.log.")
    require(source.read_bytes() == original, "Rescore or export changed the input bytes")
    parsed = derived.records(latest=False)
    require(
        [(row["task_id"], row["score"], row["correct"]) for row in parsed]
        == [("a", 1, True), ("b", 0, False)],
        "Rescore changed the known answers, values, or order",
    )
    manifest = derived.manifest()
    require(Path(manifest["rescored_from"]).resolve() == source, "Wrong manifest source")
    for row in parsed:
        provenance = row["rescoring"]
        require(Path(provenance["source"]).resolve() == source, "Wrong rescore source")
        require(Path(row["artifact_origin"]).resolve() ==
                artifacts.Artifacts(source).artifact_root(row), "Wrong artifact origin")
        created = datetime.fromisoformat(provenance["created_at"])
        require(before <= created <= after, "Rescore time is outside the invocation")
        row["artifact_origin"] = str(Path(row["artifact_origin"]).relative_to(root))
        provenance["source"] = source.name
        provenance.pop("created_at")

    receipt = read_json(report_dir / "export.json")
    require(receipt["report"] == "report.json", "Unexpected export receipt report path")
    report = read_json(report_dir / receipt["report"])
    (reported_source,) = report["sources"]
    require(Path(reported_source["path"]).resolve() == derived.path, "Wrong analyzed run")
    require(bool(report["analyses"]), "Export omitted all measurements")
    return {
        "records": parsed,
        "report_schema": report["schema_version"],
        "analyses": report["analyses"],
    }


def gui_client(directory: Path) -> testclient.TestClient:
    """Open the installed Core GUI against the given Diana workspace."""
    return testclient.TestClient(
        app.create_app(results_dir=directory, configs_dir=directory / "configs"),
        base_url="http://localhost",
        headers={"Origin": "http://localhost"},
    )


def read_rubrics(directory: Path) -> list:
    """Read persisted rubrics through the actual Core API after opening the app."""
    with gui_client(directory) as client:
        response = client.get(RUBRICS)
        require(response.status_code == 200, f"Rubric read returned {response.status_code}")
        return response.json()


def rubric_round_trip(directory: Path) -> dict:
    """Write, replay, provoke a conflict, and reopen via the real GUI provider."""
    request = {"definition": DEFINITION, "request_id": "rubric"}
    with gui_client(directory) as client:
        created = client.post(RUBRICS, json=request)
        require(created.status_code == 200, f"Rubric creation returned {created.status_code}")
        replayed = client.post(RUBRICS, json=request)
        require(replayed.status_code == 200 and replayed.json() == created.json(),
                "Retry did not return the committed rubric")
        conflict = client.post(
            RUBRICS,
            json={**request, "definition": {**DEFINITION, "name": "Different rubric"}},
        )
        require(conflict.status_code == 409, f"Expected conflict, got {conflict.status_code}")
    rows = read_rubrics(directory)
    require(rows == [created.json()], "Reopen did not recover the single committed rubric")
    row = rows[0]
    require({key: row[key] for key in DEFINITION} == DEFINITION, "Saved rubric content changed")
    return {"rows": rows, "conflict": conflict.json()}


def main() -> None:
    """Run exactly one scenario and write its observations to the working directory."""
    scenario, *inputs = sys.argv[1:]
    root = Path.cwd()
    result = {"installation": installation()}
    if scenario == "reopen" and len(inputs) == 1:
        workspace = root / "workspace"
        destination = workspace / DATABASE
        destination.parent.mkdir(parents=True)
        shutil.copyfile(inputs[0], destination)
        rows = read_rubrics(workspace)
        require(len(rows) == 1, "Reopening another installation's database lost the rubric")
        result["rubrics"] = rows
    elif scenario == "timeout" and not inputs:
        result["timeout"] = timeout_outcome(root / "timeout")
    elif scenario == "migration" and not inputs:
        timeout = timeout_outcome(root / "timeout")
        require(
            timeout == {"score_status": "runtime_error", "score": None, "correct": None},
            f"Retry logs changed the current failure: {timeout!r}",
        )
        review = rubric_round_trip(root / "workspace")
        result["behavior"] = {
            "timeout": timeout,
            "rescore": saved_run(root),
            "rubrics": review["rows"],
            "conflict": review["conflict"],
        }
    else:
        raise ValueError(f"Unexpected scenario arguments: {sys.argv[1:]!r}")
    (root / "observations.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
