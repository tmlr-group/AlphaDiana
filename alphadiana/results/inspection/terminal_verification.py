"""Retained Terminal verifier feedback; never read external metadata paths."""


def verification_graph(record):
    if record.get("agent_name") not in {"terminal_bench2_docker", "terminal_bench2_openclaw"}:
        return [], [], []
    metadata = record.get("metadata") or {}
    status, log = metadata.get("verifier_status"), metadata.get("test_output")
    if not isinstance(status, str) or not isinstance(log, str):
        return [], [], []
    identity = {"task_id": record.get("task_id"), "sample_index": record.get("sample_index", 0),
                "execution_id": metadata.get("execution_id"),
                "attempt_id": (record.get("artifact_manifest") or {}).get("attempt_id")}
    source = {"field": "metadata.verifier_status", "binding": identity,
              "attribution": "retained native verifier return, not independent rescoring"}
    subject, verifier, feedback, reward = ("terminal:runtime", "terminal:verification",
                                          "terminal:verification:log", "terminal:verification:reward")
    nodes = [
        {"id": subject, "type": "data", "kind": "environment_reference",
         "label": "Verified runtime (snapshot unavailable)",
         "content": {"container_id": metadata.get("container_id"), "image": metadata.get("docker_image"),
                     "content_version": None, "snapshot_available": False},
         "source": {"field": "metadata.container_id", "binding": identity}},
        {"id": verifier, "type": "behavior", "kind": "verification", "label": "Native task verifier",
         "status": "completed" if status == "ok" else status, "source": source,
         "duration_sec": None, "timing_scope": "verifier wall time not captured separately"},
        {"id": feedback, "type": "data", "kind": "verification_feedback", "label": "Retained verifier output",
         "content": log, "source": {"field": "metadata.test_output", "binding": identity}},
    ]
    edges = [
        {"source": "workflow", "target": subject, "kind": "produces", "evidence": "retained runtime identity; content snapshot unknown"},
        {"source": "workflow", "target": verifier, "kind": "contains", "evidence": source},
        {"source": subject, "target": verifier, "kind": "consumes", "evidence": "native verifier runs in the recorded runtime; individual file reads unavailable"},
        {"source": verifier, "target": feedback, "kind": "produces", "evidence": source},
    ]
    gaps = ["verified_environment_snapshot_unavailable", "verifier_duration_unavailable"]
    value = metadata.get("reward")
    if metadata.get("verifier_reward_observed") is True and value is not None:
        nodes.append({"id": reward, "type": "data", "kind": "verification_reward", "label": "Observed native reward",
                      "content": value, "source": {"field": "metadata.reward", "binding": identity}})
        edges.append({"source": verifier, "target": reward, "kind": "produces", "evidence": source})
        if (not record.get("rescoring") and record.get("scorer_name") == "terminal_bench2"
                and isinstance(value, str) and record.get("predicted") == value.strip()):
            edges.append({"source": verifier, "target": "output", "kind": "produces",
                          "evidence": "native Terminal harness returns reward as AgentResponse.answer; persisted terminal scorer prediction matches"})
        else:
            gaps.append("native_verifier_reward_not_bound_to_current_prediction")
    else:
        gaps.append("native_verifier_reward_unavailable")
    return nodes, edges, gaps
