"""Bounded investigation tools and drafts delegated to their canonical owners."""

import inspect

from alphadiana.results.review import contracts

DRAFT_OPERATIONS = {
    "create_queue",
    "create_case",
    "assets.save",
    "evaluator.save",
    "dashboard.save",
}

READ_OPERATIONS = frozenset(
    {
        "observe",
        "inspect",
        "workflow.report",
        "metrics.query",
        "experiment.compare",
        "assets.history",
        "dashboard.list",
        "index.query",
        "index.status",
    }
)


def validate_draft(root, operation, arguments, *, actor=None, mask=None):
    from alphadiana.results.review.workspace import ReviewWorkspace
    from alphadiana.services.research.assets import AssetWorkspace
    from alphadiana.services.research.evaluators import EvaluatorWorkspace
    from alphadiana.services.research.monitoring import MonitoringWorkspace

    if (
        operation not in DRAFT_OPERATIONS
        or not isinstance(arguments, dict)
        or "request_id" in arguments
    ):
        raise ValueError("Assistant draft requires one permitted owner operation")
    if actor is not None:
        actor.require("edit")
    if operation.startswith("assets."):
        owner, method = AssetWorkspace(root, actor=actor, mask=mask), "save_asset"
    elif operation.startswith("evaluator."):
        owner, method = (
            EvaluatorWorkspace(root, actor=actor, mask=mask),
            "save_evaluator",
        )
    elif operation.startswith("dashboard."):
        owner, method = (
            MonitoringWorkspace(root, actor=actor, mask=mask),
            "save_dashboard",
        )
    else:
        owner, method = ReviewWorkspace(root, actor=actor, mask=mask), operation
    handler = getattr(owner, method)
    inputs = {**arguments, "request_id": "assistant-draft-validation"}
    inspect.signature(handler).bind(**inputs)
    owner._preview_only = True
    return handler(**inputs)


def investigate(root, queries, *, actor=None, mask=None):
    from alphadiana.results.review.workspace import ReviewWorkspace
    from alphadiana.services.observations.run_index import ObservationIndex
    from alphadiana.services.research.assets import AssetWorkspace
    from alphadiana.services.research.experiments import ExperimentWorkspace
    from alphadiana.services.research.inspection import WorkflowInspection
    from alphadiana.services.research.monitoring import MonitoringWorkspace

    if not isinstance(queries, list) or not 1 <= len(queries) <= 8:
        raise ValueError("Investigation requires 1–8 explicit read-only queries")
    if actor is not None:
        actor.require("read")
    reviews = ReviewWorkspace(root, actor=actor, mask=mask)
    metrics = MonitoringWorkspace(root, actor=actor, mask=mask)
    assets = AssetWorkspace(root, actor=actor, mask=mask)
    experiments = ExperimentWorkspace(root, actor=actor, mask=mask)
    inspection = WorkflowInspection(root, mask=mask or (lambda value: value))
    index = ObservationIndex(root, actor=actor, mask=mask)
    handlers = {
        "observe": reviews.observe,
        "inspect": reviews.inspect,
        "workflow.report": inspection.report,
        "metrics.query": metrics.query_metrics,
        "experiment.compare": experiments.comparison_gate,
        "assets.history": assets.asset_history,
        "dashboard.list": metrics.dashboards,
        "index.query": index.query,
        "index.status": index.status,
    }
    results, total_bytes = [], 0
    for query in queries:
        if not isinstance(query, dict) or set(query) != {"operation", "arguments"}:
            raise ValueError("Investigation query requires operation and arguments")
        operation, arguments = query["operation"], query["arguments"]
        if (
            operation not in handlers
            or not isinstance(arguments, dict)
            or set(arguments) & {"actor", "mask", "cancellation", "results_dir"}
        ):
            raise ValueError(
                "Investigation tool is unavailable or contains private context"
            )
        handler = handlers[operation]
        inspect.signature(handler).bind(**arguments)
        result = handler(**arguments)
        if mask is not None:
            result = mask(result)
        total_bytes += len(contracts.canonical(result).encode())
        if total_bytes > 64 * 1024:
            raise ValueError(
                "Investigation evidence exceeds its 64 KiB context; select a smaller cohort"
            )
        results.append(
            {
                "kind": "query",
                "operation": operation,
                "arguments": arguments,
                "snapshot_sha256": contracts.digest(result),
                "result": result,
            }
        )
    return results
