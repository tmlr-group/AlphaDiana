"""Evidence-based behavior/data graphs; list order never implies causality.

An optional adapter maps a saved record and its evidence to explicit events:
id/kind/label, inputs (data IDs), outputs ({id, content}), depends_on (event IDs),
parent_id, timing and source. The common projection works for any harness.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable
from copy import deepcopy

TraceAdapter = Callable[[dict, dict], list[dict]]
_TRACE_ADAPTERS: dict[str, TraceAdapter] = {}


def register_trace_adapter(harness_name: str, adapter: TraceAdapter) -> None:
    """Register an observation parser before analysis/dashboard startup.

    This registry belongs to saved-evidence interpretation, not harness execution.
    Unregistered harnesses always retain the common projection.
    """
    if not harness_name or not callable(adapter):
        raise ValueError("A harness name and callable trace adapter are required")
    if harness_name in _TRACE_ADAPTERS:
        raise ValueError(f"Trace adapter already registered for {harness_name}")
    _TRACE_ADAPTERS[harness_name] = adapter


def common_events(record: dict, evidence: dict) -> list[dict]:
    """Project message/tool evidence without reconstructing unobserved requests."""
    events = []
    pending: dict[str, list[dict]] = {}
    for index, step in enumerate(
        evidence.get("trajectory", record.get("trajectory", []))
    ):
        if not isinstance(step, dict):
            raise TypeError(f"trajectory[{index}] must be an object")
        identity = f"step:{index}"
        role = step.get("role", "unknown")
        kind = step.get("type") or (
            "model_response" if role == "assistant" else "message"
        )
        # Native assistant turns can carry both a model response and tool calls.
        # Preserve the response as the parent, then project each call separately.
        if role == "assistant" and (
            kind == "message"
            or (
                step.get("tool_calls") and kind in {"tool_call", "tool_use", "toolcall"}
            )
        ):
            kind = "model_response"
        event = {
            "id": identity,
            "kind": kind,
            "label": f"{role}: {kind}",
            "source": {
                "field": f"trajectory[{index}]",
                "native_event_id": step.get("native_event_id"),
            },
            "outputs": [
                {
                    "id": identity + ":content",
                    "content": step.get("content", step.get("text", "")),
                }
            ],
        }
        for key in (
            "clock_domain",
            "started_at",
            "ended_at",
            "duration_sec",
            "timestamp",
            "agent_id",
            "session_id",
            "sender",
            "recipient",
            "usage",
            "status",
        ):
            if key in step:
                event[key] = step[key]
        if step.get("thinking"):
            event["outputs"].append(
                {
                    "id": identity + ":reasoning",
                    "content": step["thinking"],
                    "kind": "reasoning",
                }
            )
        calls = step.get("tool_calls") or []
        if kind in {"tool_call", "tool_use", "toolcall"} and not calls:
            calls = [step]
            event["kind"] = "tool_call_record"
        events.append(event)
        for ci, call in enumerate(calls):
            function = call.get("function") or {}
            call_id = call.get("id")
            args_id = f"{identity}:arguments:{ci}"
            event["outputs"].append(
                {
                    "id": args_id,
                    "content": function.get(
                        "arguments", call.get("input", call.get("arguments", {}))
                    ),
                }
            )
            tool = {
                "id": f"{identity}:call:{ci}",
                "kind": "tool_call",
                "label": str(
                    function.get("name")
                    or call.get("tool")
                    or call.get("name")
                    or "tool"
                ),
                "inputs": [args_id],
                "outputs": [],
                "source": {**event["source"], "native_call_id": call_id},
            }
            events.append(tool)
            if call_id:
                pending.setdefault(str(call_id), []).append(tool)
        results = list(step.get("tool_results") or [])
        if not results and (role == "tool" or kind in {"tool_result", "toolresult"}):
            results.append(step)
        for ri, result in enumerate(results):
            call_id = result.get("tool_call_id") or result.get("tool_use_id")
            matches = pending.get(str(call_id), []) if call_id else []
            if len(matches) == 1:
                output_id = f"{identity}:tool_result:{ri}"
                matches[0]["outputs"].append(
                    {
                        "id": output_id,
                        "content": result.get("content", ""),
                        "source": event["source"],
                    }
                )
                event.setdefault("inputs", []).append(output_id)
                pending.pop(str(call_id))
            else:
                event.setdefault("gaps", []).append(
                    "tool_result_without_unambiguous_call_id"
                )
    return events


def direct_llm_events(record: dict, evidence: dict) -> list[dict]:
    """Bind the single-call DirectLLM response to its recorded request context.

    This contract is specific to DirectLLM. Other harnesses may put accumulated
    history in request_messages, so the same attribution is not applied to them.
    Content matching only resolves the normalized projection of this one saved
    response; ambiguous repeated responses remain unassociated.
    """
    events = common_events(record, evidence)
    response = evidence.get("response_json", record.get("response_json")) or {}
    choices = response.get("choices", [])
    if not isinstance(choices, list) or len(choices) != 1:
        return events
    message = choices[0].get("message")
    if not isinstance(message, dict) or message.get("role") != "assistant":
        return events
    messages = evidence.get("request_messages", record.get("request_messages", []))
    request = {
        "id": "direct-request:0", "kind": "model_request",
        "label": "Recorded DirectLLM request",
        "inputs": [f"request-message:{index}" for index in range(len(messages))],
        "outputs": [{"id": "direct-request:0:response", "kind": "response_payload",
                     "content": message,
                     "source": {"field": "response_json.choices[0].message"}}],
        "source": {"field": "request_messages",
                   "attribution": "DirectLLM single-call request/response contract"},
    }
    if not messages:
        request["gaps"] = ["direct_request_context_unavailable"]
    events.append(request)
    from alphadiana.results.trace import normalize_persisted_trajectory, normalize_reasoning_trajectory

    normalized = normalize_persisted_trajectory([{
        "role": "assistant", "content": message.get("content", ""),
        "thinking": message.get("reasoning_content", ""),
    }])
    if not normalized:
        request.setdefault("gaps", []).append("direct_response_normalized_content_unavailable")
        return events
    normalized_message = normalized[0]
    def normalized_content(value):
        rows = normalize_persisted_trajectory([{"role": "assistant", "content": value}])
        return rows[0].get("content") if rows else None

    matches = [event for event in events if event.get("kind") == "model_response"
               and event.get("outputs")
               and normalized_content(event["outputs"][0].get("content")) == normalized_message.get("content")]
    if len(matches) != 1:
        request.setdefault("gaps", []).append("direct_response_without_unambiguous_trace_identity")
        return events
    event = matches[0]
    event.setdefault("inputs", []).append("direct-request:0:response")
    reasoning = normalized_message.get("thinking")
    if not isinstance(reasoning, str) or not reasoning:
        return events
    retained = evidence.get("reasoning_trajectory", record.get("reasoning_trajectory", []))
    normalized_reasoning = normalize_reasoning_trajectory(retained) if len(retained) == 1 else []
    if retained and not (len(normalized_reasoning) == 1
                         and normalized_reasoning[0].get("content") == reasoning):
        event.setdefault("gaps", []).append("retained_reasoning_not_uniquely_bound_to_response")
        return events
    if not any(output.get("kind") == "reasoning" for output in event["outputs"]):
        event["outputs"].append({
            "id": event["id"] + ":reasoning", "kind": "reasoning",
            "label": "Recorded response reasoning", "content": reasoning,
            "source": {"field": "response_json.choices[0].message.reasoning_content",
                       "corroborating_field": "reasoning_trajectory[0]" if retained else None},
        })
    return events


def opencode_events(record: dict, evidence: dict) -> list[dict]:
    """Decode Diana's retained OpenCode tool envelopes, keeping explicit IDs."""
    trajectory = deepcopy(evidence.get("trajectory", record.get("trajectory", [])))
    for step in trajectory:
        if not isinstance(step, dict) or step.get("type") not in {
            "tool_use",
            "tool_result",
        }:
            continue
        content = step.get("content")
        if not isinstance(content, str):
            continue
        try:
            payload = json.loads(content)
        except ValueError:
            continue
        if not isinstance(payload, dict):
            continue
        call_id = payload.get("call_id")
        if not isinstance(call_id, str) or not call_id:
            continue
        if step["type"] == "tool_use" and isinstance(payload.get("tool"), str):
            step.update(id=call_id, tool=payload["tool"], input=payload.get("input"))
        elif step["type"] == "tool_result" and "output" in payload:
            step.update(tool_call_id=call_id, content=payload["output"])
            if payload.get("error") is not None:
                step["status"] = "error"
    return common_events(record, {**evidence, "trajectory": trajectory})


def terminal_request_events(record, evidence, events):
    """Reconstruct v1.0 append-only context, explicitly labeled protocol-derived."""
    from alphadiana.results.trace import normalize_request_messages

    trajectory = evidence.get("trajectory", record.get("trajectory", []))
    messages = evidence.get("request_messages", record.get("request_messages", []))
    metadata = record.get("metadata") or {}
    assistants = [i for i, step in enumerate(trajectory) if step.get("role") == "assistant"]
    valid = (
        record.get("agent_version") == "1.0" and metadata.get("runner") == "direct_llm"
        and len(trajectory) >= 3 and len(messages) == len(trajectory)
        and normalize_request_messages(messages) == normalize_request_messages(trajectory)
        and [step.get("role") for step in trajectory[:2]] == ["system", "user"]
        and all(step.get("role") == ("assistant" if i % 2 == 0 else "user")
                for i, step in enumerate(trajectory[2:], 2))
        and all(str(step.get("content", "")).startswith("$ ")
                for i, step in enumerate(trajectory) if i > 1 and step.get("role") == "user")
        and metadata.get("rounds_used") == len(assistants)
    )
    if not valid:
        if events:
            events[0].setdefault("gaps", []).append("terminal_request_context_contract_unverified")
        return events
    for index in assistants:
        source = {
            "field": f"request_messages[:{index}]",
            "relationship": "protocol_derived",
            "protocol": "direct_llm_terminal.append_only.v1",
            "native_agent_version": "1.0",
            "audited_revision": "d4e91e45",
            "audited_source_sha256": "9156e44302ac0bc4a99d3c6e5bd8b6d56c1dd827bc70e82ddf1e475dad83375a",
            "attribution": "matching retained histories and fixed-revision append-only producer contract; not per-request capture",
        }
        eid = f"terminal-request:{index}"
        event = {"id": eid, "kind": "model_request", "label": "Request context (protocol-derived)",
                 "inputs": [f"step:{prior}:content" for prior in range(index)],
                 "outputs": [{"id": eid + ":response", "kind": "response_payload",
                              "content": trajectory[index].get("content", ""), "source": source}],
                 "source": source}
        # This edge is contract-derived too; do not relabel the raw response node.
        events[index].setdefault("inputs", []).append(eid + ":response")
        events[index].setdefault("input_derivations", {})[eid + ":response"] = "protocol_derived"
        events.append(event)
    events[0].setdefault("gaps", []).append("request_context_protocol_derived_not_individually_captured")
    return events


def terminal_command_events(record: dict, evidence: dict) -> list[dict]:
    """Expose DirectLLM's executed command batches without inventing call IDs.

    This harness emits user turns beginning '$ ' only for executed shell batches.
    Command output can itself contain '$ ', so retain the whole batch verbatim
    instead of pretending those delimiters establish individual command results.
    """
    events = common_events(record, evidence)
    trajectory = evidence.get("trajectory", record.get("trajectory", []))
    for index, (event, step) in enumerate(zip(events, trajectory, strict=True)):
        if step.get("role") == "user" and str(step.get("content", "")).startswith("$ "):
            event.update(kind="tool_batch", label="Executed shell command batch")
            event["outputs"][0]["kind"] = "tool_result"
            event["source"]["attribution"] = (
                "native executed batch transcript; per-command boundaries unavailable"
            )
            if index and trajectory[index - 1].get("role") == "assistant":
                commands = [
                    line.lstrip()[2:].rstrip()
                    for line in str(
                        trajectory[index - 1].get("content", "")
                    ).splitlines()
                    if line.lstrip().startswith("$ ") and line.lstrip()[2:].strip()
                ]
                if commands and step["content"].startswith("$ " + commands[0] + "\n"):
                    arguments = event["id"] + ":commands"
                    events[index - 1]["outputs"].append(
                        {
                            "id": arguments,
                            "content": commands,
                            "source": {
                                "field": f"trajectory[{index - 1}]",
                                "attribution": "native shell-batch protocol",
                            },
                        }
                    )
                    event["inputs"] = [arguments]
                    event["input_derivations"] = {arguments: "protocol_derived"}
    return terminal_request_events(record, evidence, events)


def build_information_flow(
    record: dict, evidence: dict | None = None, *, adapter: TraceAdapter | None = None
) -> dict:
    """Build a versioned graph using one projection, never duplicate projections."""
    if adapter is None and isinstance(evidence, dict) and "saved_provider_trace" in evidence:
        from alphadiana.results.inspection.provider_exchanges import saved_provider_events

        adapter = saved_provider_events
    if adapter is None:
        adapter = _TRACE_ADAPTERS.get(record.get("agent_name"))
    if adapter is None and record.get("agent_name") == "direct_llm":
        adapter = direct_llm_events
    if adapter is None and record.get("agent_name") in {
        "opencode",
        "terminal_bench2_opencode",
    }:
        adapter = opencode_events
    if adapter is None and record.get("agent_name") == "terminal_bench2_docker":
        adapter = terminal_command_events
    diagnostics = []
    record = dict(record)
    if evidence is not None and not isinstance(evidence, dict):
        diagnostics.append("invalid_graph_evidence: evidence must be an object")
        evidence = {}
    evidence = dict(evidence or {})
    for origin, payload in (("record", record), ("evidence", evidence)):
        for field in ("trajectory", "request_messages", "reasoning_trajectory"):
            if field not in payload:
                continue
            value = payload[field]
            if value is None:
                payload[field] = []
            elif not isinstance(value, list):
                diagnostics.append(f"invalid_graph_evidence: {origin}.{field} must be a list")
                if origin == "evidence":
                    payload.pop(field)  # Use the retained record if the sidecar is damaged.
                else:
                    payload[field] = []
    observation = (record.get("metadata") or {}).get("workflow_observation") or {}
    identity = {
        "run_id": record.get("run_id"),
        "task_id": record["task_id"],
        "sample_index": record.get("sample_index", 0),
        "attempt_id": record.get("attempt_id") or (record.get("artifact_manifest") or {}).get("attempt_id"),
        "execution_id": (record.get("metadata") or {}).get("execution_id"),
        "agent": record.get("agent_name"),
    }
    nodes = [
        {
            "id": "input",
            "type": "data",
            "kind": "input",
            "label": "Task input",
            "content": record.get("problem", ""),
            "source": {"field": "problem"},
        },
        {
            **observation,
            "id": "workflow",
            "type": "behavior",
            "kind": "workflow",
            "label": record.get("agent_name") or "Workflow",
            "status": record.get("score_status"),
            "source": {"field": "record"},
            "token_usage": record.get("token_usage", {}),
            "usage_scope": "entire attempt; do not add child usage again",
        },
        {
            "id": "output",
            "type": "data",
            "kind": "output",
            "label": "Final output",
            "content": record.get("predicted"),
            "source": {"field": "predicted"},
        },
    ]
    edges = [
        {
            "source": "input",
            "target": "workflow",
            "kind": "consumes",
            "evidence": "Diana execution boundary",
        },
        {
            "source": "workflow",
            "target": "output",
            "kind": "produces",
            "evidence": ("Retained published output; controller lineage unavailable"
                         if (record.get("metadata") or {}).get("offline_import")
                         else "AgentResponse.answer"),
        },
    ]
    for index, message in enumerate(
        evidence.get("request_messages", record.get("request_messages", []))
    ):
        mid = f"request-message:{index}"
        nodes.append(
            {
                "id": mid,
                "type": "data",
                "kind": "request_message",
                "label": "Recorded request message",
                "content": message,
                "source": {"field": f"request_messages[{index}]"},
            }
        )
        edges.append(
            {
                "source": mid,
                "target": "workflow",
                "kind": "consumes",
                "evidence": "AgentResponse.request_messages; individual request attribution unavailable",
            }
        )
    try:
        events = (adapter or common_events)(deepcopy(record), deepcopy(evidence))
        graph_nodes, graph_edges = [], []
        identities = {n["id"] for n in nodes}
        for event in events:
            eid = event["id"]
            if not isinstance(event.get("kind", "unknown"), str):
                raise ValueError(f"Event {eid!r} kind must be a string")
            if not isinstance(eid, str) or eid in identities:
                raise ValueError(f"Duplicate or invalid event identity: {eid!r}")
            identities.add(eid)
            graph_nodes.append(
                {**event, "type": "behavior", "label": event.get("label", eid)}
            )
            graph_edges.append(
                {
                    "source": event.get("parent_id", "workflow"),
                    "target": eid,
                    "kind": "contains",
                    "evidence": event.get("source", {}),
                }
            )
            for output in event.get("outputs", []):
                oid = output["id"]
                if not isinstance(oid, str) or oid in identities:
                    raise ValueError(f"Duplicate or invalid data identity: {oid!r}")
                identities.add(oid)
                graph_nodes.append(
                    {
                        **output,
                        "type": "data",
                        "kind": output.get("kind", "message"),
                        "label": output.get("label", "Output"),
                        "source": output.get("source", event.get("source", {})),
                    }
                )
                graph_edges.append(
                    {
                        "source": eid,
                        "target": oid,
                        "kind": "produces",
                        "evidence": event.get("source", {}),
                    }
                )
            for source in event.get("inputs", []):
                graph_edges.append(
                    {
                        "source": source,
                        "target": eid,
                        "kind": "consumes",
                        "derivation": event.get("input_derivations", {}).get(source),
                        "evidence": event.get("source", {}),
                    }
                )
            for predecessor in event.get("depends_on", []):
                graph_edges.append(
                    {
                        "source": predecessor,
                        "target": eid,
                        "kind": "control",
                        "evidence": event.get("source", {}),
                    }
                )
            diagnostics.extend(event.get("gaps", []))
        for edge in graph_edges:
            if isinstance(edge.get("evidence"), dict) and edge["evidence"].get("relationship") == "protocol_derived":
                edge["derivation"] = "protocol_derived"
            if edge["source"] not in identities or edge["target"] not in identities:
                raise ValueError(f"Unresolved graph reference: {edge}")
        json.dumps({"nodes": graph_nodes, "edges": graph_edges}, allow_nan=False)
        nodes.extend(graph_nodes)
        edges.extend(graph_edges)
    except Exception as exc:  # noqa: BLE001 -- plugin failure yields a basic graph with explicit diagnostics
        diagnostics.append(f"projection_failed: {type(exc).__name__}: {exc}")
    if not any(n.get("kind") == "reasoning" for n in nodes):
        for index, reasoning in enumerate(
            evidence.get("reasoning_trajectory", record.get("reasoning_trajectory", []))
        ):
            rid = f"reasoning-record:{index}"
            nodes.append(
                {
                    "id": rid,
                    "type": "data",
                    "kind": "reasoning",
                    "label": "Recorded reasoning",
                    "content": reasoning,
                    "source": {"field": f"reasoning_trajectory[{index}]"},
                }
            )
            edges.append(
                {
                    "source": "workflow",
                    "target": rid,
                    "kind": "produces",
                    "evidence": "recorded reasoning; individual request attribution unavailable",
                }
            )
    from alphadiana.results.inspection.terminal_verification import verification_graph

    try:
        verifier_nodes, verifier_edges, verifier_gaps = verification_graph(record)
        if {n["id"] for n in nodes} & {n["id"] for n in verifier_nodes}:
            raise ValueError("terminal_verifier_graph_identity_conflict")
        json.dumps({"nodes": verifier_nodes, "edges": verifier_edges}, allow_nan=False)
    except (ValueError, TypeError, KeyError) as exc:
        diagnostics.append(f"verification_projection_failed: {type(exc).__name__}: {exc}")
    else:
        nodes.extend(verifier_nodes)
        edges.extend(verifier_edges)
        diagnostics.extend(verifier_gaps)
    graph = {
        "schema_version": "alphadiana.information-flow.v1",
        "identity": identity,
        "nodes": nodes,
        "edges": edges,
        "coverage": {
            "projection": getattr(adapter, "__name__", "common_events"),
            "source": "workflow_evidence" if evidence else "legacy_record",
            "behavior_counts": dict(
                Counter(
                    n.get("kind", "unknown") for n in nodes if n["type"] == "behavior"
                )
            ),
            "timed_behaviors": sum(
                n.get("duration_sec") is not None
                for n in nodes
                if n["type"] == "behavior"
            ),
            "dependency_scope": "recorded references and explicitly labeled protocol-derived relationships; message order alone is not causality",
            "internal_completeness": "not established",
            "diagnostics": diagnostics,
        },
    }

    from alphadiana.results.inspection.timing import graph_timing

    graph["timing"] = graph_timing(graph)
    trace = evidence.get("saved_provider_trace")
    if (isinstance(trace, dict) and trace.get("domain") == "bio"
            and not any(g.startswith("projection_failed:") for g in diagnostics)):
        from alphadiana._extensions import extension_available

        if extension_available("bio"):
            from alphadiana.results.bio.observations import inspect_bio_trace

            try:
                graph["inspection"] = inspect_bio_trace(trace, record.get("predicted") or {})
            except (ValueError, TypeError, KeyError) as exc:
                diagnostics.append(f"bio_inspection_unavailable: {exc}")
        else:
            diagnostics.append("bio_inspection_unavailable: install alphadiana[bio]")
    return graph


def related_nodes(
    graph: dict, node_id: str, *, direction: str = "upstream"
) -> list[str]:
    """Traverse data/control edges; ownership never implies data dependency."""
    if direction not in {"upstream", "downstream"}:
        raise ValueError("direction must be upstream or downstream")
    if node_id not in {node["id"] for node in graph["nodes"]}:
        raise KeyError(node_id)
    seen, pending = {node_id}, [node_id]
    while pending:
        current = pending.pop()
        for edge in graph["edges"]:
            if edge["kind"] == "contains":
                continue
            start, end = (
                (edge["target"], edge["source"])
                if direction == "upstream"
                else (edge["source"], edge["target"])
            )
            if start == current and end not in seen:
                seen.add(end)
                pending.append(end)
    return sorted(seen - {node_id})
