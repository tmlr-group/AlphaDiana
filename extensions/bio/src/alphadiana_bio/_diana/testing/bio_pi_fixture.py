"""Explicit synthetic Bio/Pi flow fixture, without STATE weights or TEST labels."""

from __future__ import annotations

import hashlib
import json
import sys
import uuid
from pathlib import Path


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(value, indent=2, allow_nan=False) + "\n").encode()
    path.write_bytes(payload)
    reference = path.with_name(path.stem + ".approved-" + uuid.uuid4().hex + ".json")
    reference.write_bytes(payload)
    reference.chmod(0o400)
    return {
        "path": str(path.resolve()),
        "sha256": "sha256:" + hashlib.sha256(payload).hexdigest(),
        "reference_path": str(reference.resolve()),
    }


PI_METHOD = {"kind": "agent", "name": "pi", "source_revision": "pi-mcp-v1"}
APOLLO_METHOD = {
    "kind": "agent",
    "name": "apollo",
    "source_revision": "apollo-execution-api-v1",
}


def create_fixture(
    root, *, grants=("state_predict",), fail_prediction=False, agent_method=None
):
    from alphadiana.benchmarks.bio.score_artifact import BioPublicTask, TrainExample

    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=False)
    sha = "sha256:" + hashlib.sha256(b"constructed-bio-pi-flow-v1").hexdigest()
    candidates = ("GENE_A", "GENE_B", "GENE_C", "GENE_D")
    public = BioPublicTask(
        unit_id="constructed-pi-bio",
        dataset_id="constructed_bio_pi",
        source_revision="constructed-v1",
        official_split=1,
        split_digest=sha,
        task_package_digest=sha,
        cell_context="constructed",
        candidate_ids=candidates,
        target_ids=("CONSTRUCTED_TARGET",),
        train_ids=("TRAIN_A",),
        train_examples=(
            TrainExample(pert="TRAIN_A", pheno="CONSTRUCTED_TARGET", mean_diff=0.1),
        ),
    )
    effects = dict(zip(candidates, (0.9, 0.2, -0.1, -0.4)))
    labels = _write(
        root / "private/labels.json",
        {
            "synthetic": True,
            "private_canary": "BIO_PI_PRIVATE_LABEL_CANARY",
            "rows": [
                {"pert": c, "pheno": public.target_ids[0], "hit": c == "GENE_A"}
                for c in candidates
            ],
        },
    )
    manifest = _write(
        root / "manifest.json",
        {
            "schema_version": 1,
            "tasks": [
                {
                    "public": public.model_dump(mode="json"),
                    "mcp_tool_grants": list(grants),
                    "agent_method": dict(agent_method or PI_METHOD),
                    "evaluator": {
                        "kind": "constructed_fixture",
                        "synthetic": True,
                        "labels": labels,
                    },
                }
            ],
        },
    )
    provider_config = {
        "artifact_root": str(root / "provider-artifacts"),
        "call_log": str(root / "predictor-calls.jsonl"),
        "candidate_ids": list(candidates),
        "target_id": public.target_ids[0],
        "effects": effects,
        "fail_prediction": fail_prediction,
    }
    provider_path, expected_path = (
        root / "provider.json",
        root / "provider.expected.json",
    )
    payload = json.dumps(provider_config, indent=2, allow_nan=False) + "\n"
    for path in (provider_path, expected_path):
        path.write_text(payload)
    provider = {"path": str(provider_path), "expected_path": str(expected_path)}
    return {
        "root": root,
        "public": public,
        "manifest": manifest,
        "provider": provider,
        "grants": list(grants),
        "effects": effects,
    }


def make_executor(config):
    """Apollo owns all tool contracts; only this fixture's predictor is synthetic."""
    from alphaapollo.domains.bio.tools import (
        PREDICTED_CELLS_ARTIFACT_TYPE,
        BioScientificToolExecutor,
        StatePrediction,
    )
    from alphaapollo.tool_execution import ArtifactStore

    store = ArtifactStore(config["artifact_root"])
    basal = store.ref(
        store.put(
            b'{"constructed_control":true}',
            type_="application/json",
            created_by="constructed-bio-flow",
        )
    )

    def predict(*, candidate_ids, **kwargs):
        # Execute on each request; this is deliberately not a scientific STATE run.
        with Path(config["call_log"]).open("a") as stream:
            stream.write(
                json.dumps({"candidate_ids": candidate_ids, "synthetic": True}) + "\n"
            )
        if config.get("fail_prediction"):
            raise RuntimeError("constructed predictor failure")
        matrix = store.ref(
            store.put(
                b"constructed-no-expression-matrix",
                type_=PREDICTED_CELLS_ARTIFACT_TYPE,
                created_by="constructed-bio-flow",
            )
        )
        return StatePrediction(
            data={
                "effects": {c: config["effects"][c] for c in candidate_ids},
                "target_id": config["target_id"],
                "synthetic": True,
                "effect_semantics": "constructed_target_response",
                "score_direction": "higher_is_better",
            },
            predicted_cells=matrix,
        )

    def forbidden(**kwargs):
        raise AssertionError("The MCP provider cannot access evaluator labels")

    return BioScientificToolExecutor(
        artifact_store=store,
        state_predictor=predict,
        benchmark_validator=forbidden,
        state_revision="constructed-no-model-v1",
        benchmark_revision="constructed-v1",
        frozen_candidate_ids=tuple(config["candidate_ids"]),
        state_basal_artifact=basal,
        allowed_tool_ids=("state_predict", "response_analyze", "effect_to_hit_rank"),
    )


def agent_config(fixture, *, pi_bin, process_root, api_base, model, api_key="keyless"):
    Path(process_root).mkdir(mode=0o700, parents=True, exist_ok=True)
    return {
        "runtime": "process",
        "pi_bin": str(pi_bin),
        "process_root": str(process_root),
        "api_base": api_base,
        "api_key": api_key,
        "model": model,
        "timeout": 90,
        "max_tokens": 1024,
        "max_turns": len(fixture["grants"]) + 1,
        "system_prompt": (
            "This is a tiny synthetic transport test. Call each granted tool once, in order: "
            + ", ".join(fixture["grants"])
            + ". Request every task candidate in state_predict. "
            "Use the response artifact IDs for dependent calls. After tool results, return only "
            "JSON matching answer_schema. Copy the task_digest, candidate_ids and target_ids "
            'exactly. Use method {"kind":"agent","name":"pi","source_revision":"pi-mcp-v1"}. '
            "Use the returned signed effects/scores as hit_score, retaining candidate-major order. "
            "No markdown, extra keys or tool calls after the budget is exhausted. "
            "If a tool fails, report the failure instead of inventing scores."
        ),
        "tool_session": tool_session_config(fixture),
    }


def tool_session_config(fixture, *, max_calls=None, timeout_s=15):
    """Diana's task-owned MCP service over the fixture provider and its grants."""
    from alphaapollo.domains.bio.tools.mcp import bio_external_bridge

    calls = len(fixture["grants"]) if max_calls is None else max_calls
    server = bio_external_bridge(
        factory="alphadiana.testing.bio_pi_fixture:make_executor",
        config=fixture["provider"]["path"],
        tool_ids=fixture["grants"],
        timeout_s=timeout_s,
        max_tool_calls=calls,
    )
    server["command"] = sys.executable
    server["args"] += ["--session-id", "{task_session_id}"]
    return {
        "server": server,
        "tool_ids": list(fixture["grants"]),
        "max_calls": calls,
        "call_timeout_s": timeout_s,
        "files": [
            {
                "path": fixture["provider"]["path"],
                "expected_path": fixture["provider"]["expected_path"],
            }
        ],
    }


def apollo_run_config(fixture, *, solver_config, output_root, run_id, max_calls=3):
    """A one-task Diana run of Apollo's solver recipe through the MCP session."""
    return {
        "run_id": run_id,
        "output_dir": str(fixture["root"] / "results"),
        "max_concurrent": 1,
        "num_samples": 1,
        "task_retries": 0,
        "strict_report": True,
        "strict_isolation": False,
        "agent": {
            "name": "apollo",
            "version": "execution-api.v1",
            "config": {
                "config_path": str(Path(solver_config).resolve()),
                "output_root": str(Path(output_root).resolve()),
                "tool_session": tool_session_config(fixture, max_calls=max_calls),
            },
        },
        "benchmark": {"name": "perturbhd", "config": {"manifest": fixture["manifest"]}},
        "scorer": {"name": "perturbhd", "config": {"allow_constructed_fixtures": True}},
    }


def run_fixture(fixture, config, *, run_id="bio-pi-flow"):
    import alphadiana as ad

    return ad.runner(
        output_dir=str(fixture["root"] / "results"),
        run_id=run_id,
        max_concurrent=1,
        num_samples=1,
        task_retries=0,
        strict_report=True,
    ).compute(
        data=ad.dataset("perturbhd", manifest=fixture["manifest"]),
        agent=ad.agent("pi", version="pi-mcp-v1", **config),
        scorer=ad.scorer.create("perturbhd", allow_constructed_fixtures=True),
    )
