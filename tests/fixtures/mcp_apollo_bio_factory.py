"""Trusted constructed artifact factory for the installed Apollo MCP entrypoint."""

import json
import sys


def forbidden_backend(**kwargs):
    raise AssertionError("Transport qualification must not run scientific models")


def artifact_ref(config):
    from alphaapollo.tool_execution import ArtifactStore

    store = ArtifactStore(config["root"])
    artifact = store.put(
        b'{"message":"APOLLO_MCP_ROUNDTRIP_OK"}',
        type_="application/json",
        created_by="transport-fixture",
    )
    return store, store.ref(artifact)


def make_executor(config):
    from alphaapollo.domains.bio.tools import BioScientificToolExecutor

    store, ref = artifact_ref(config)
    return BioScientificToolExecutor(
        artifact_store=store,
        state_predictor=forbidden_backend,
        benchmark_validator=forbidden_backend,
        state_revision="constructed-no-model",
        benchmark_revision="constructed-no-benchmark",
        frozen_candidate_ids=("G1",),
        granted_artifacts=(ref,),
        allowed_tool_ids=("artifact_get",),
    )


if __name__ == "__main__":
    with open(sys.argv[1]) as stream:
        config = json.load(stream)
    _, ref = artifact_ref(config)
    print(json.dumps({"artifact_id": ref.id}))
