"""Timing derived from recorded graph intervals and explicit dependency edges."""

import math
from collections import defaultdict, deque


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def recorded_interval(node):
    start, duration, domain = node.get("started_at"), node.get("duration_sec"), node.get("clock_domain")
    if not number(start) or not number(duration) or duration < 0:
        return None, "Start/end interval not recorded"
    if not isinstance(domain, str) or not domain:
        return None, "Shared clock domain not established"
    end = start + duration
    if node.get("ended_at") is not None and (not number(node["ended_at"]) or abs(node["ended_at"] - end) > 1e-6):
        return None, "Start/end/duration disagree"
    return (start, end, domain), None


def overlap_segments(values):
    changes = defaultdict(list)
    for left, right, key in values:
        if right > left:
            changes[left].append((key, True))
            changes[right].append((key, False))
    active, previous, segments = set(), None, []
    for instant in sorted(changes):
        if previous is not None and instant > previous:
            segments.append({"started_at": previous, "ended_at": instant, "count": len(active), "node_ids": sorted(active)})
        for key, entering in changes[instant]:
            if not entering:
                active.discard(key)
        for key, entering in changes[instant]:
            if entering:
                active.add(key)
        previous = instant
    return segments


def graph_timing(graph):
    internal = {n["id"]: n for n in graph["nodes"] if n["id"] not in {"input", "output", "workflow"}}
    behavior = {key: n for key, n in internal.items() if n["type"] == "behavior"}
    parents = {e["source"] for e in graph["edges"] if e["kind"] == "contains" and e["target"] in behavior}
    leaves = {key: n for key, n in behavior.items() if key not in parents}
    durations, stages, clocks, diagnostics = {}, defaultdict(list), defaultdict(list), []
    timeline_clocks, unplaced = defaultdict(list), []
    for key, node in behavior.items():
        interval, reason = recorded_interval(node)
        if interval is None:
            unplaced.append({"id": key, "reason": reason, "duration_sec": node.get("duration_sec") if number(node.get("duration_sec")) else None})
        else:
            start, end, domain = interval
            timeline_clocks[domain].append({"id": key, "started_at": start, "ended_at": end,
                "duration_sec": node["duration_sec"], "is_context": key in parents,
                "timing_scope": node.get("timing_scope", "recorded_behavior_interval")})
    for key, node in leaves.items():
        duration = node.get("duration_sec")
        duration = duration if number(duration) and duration >= 0 else None
        durations[key] = duration
        stages[node.get("kind", "unknown")].append(duration)
        interval, _ = recorded_interval(node)
        if interval is not None:
            start, end, domain = interval
            clocks[domain].append((start, end, key))
    groups = []
    for kind, values in sorted(stages.items()):
        known = [v for v in values if v is not None]
        groups.append({"kind": kind, "nodes": len(values), "timed_nodes": len(known),
                       "observed_work_sec": sum(known) if known else None,
                       "total_work_sec": sum(known) if len(known) == len(values) else None})
    intervals = []
    for domain, values in sorted(clocks.items()):
        ordered = sorted(values)
        start, end = ordered[0][:2]
        active = 0
        for left, right, _ in ordered[1:]:
            if left > end:
                active += end - start
                start, end = left, right
            else:
                end = max(end, right)
        active += end - start
        span = max(v[1] for v in values) - min(v[0] for v in values)
        work = sum(right - left for left, right, _ in values)
        segments = overlap_segments(values)
        maximum = max((segment["count"] for segment in segments), default=0)
        intervals.append({"clock_domain": domain, "nodes": len(values), "span_sec": span,
                          "active_sec": active, "gap_sec": max(0, span - active),
                          "work_sec": work, "average_parallelism": work / active if active else None,
                          "max_concurrency": maximum, "segments": segments})
    # Data nodes transmit explicit dependencies but have no execution cost.
    adjacency, indegree = defaultdict(set), dict.fromkeys(internal, 0)
    for edge in graph["edges"]:
        source, target = edge["source"], edge["target"]
        if edge["kind"] == "contains" or edge.get("derivation") or source not in internal or target not in internal:
            continue
        if target not in adjacency[source]:
            adjacency[source].add(target)
            indegree[target] += 1
    queue = deque(sorted(key for key, degree in indegree.items() if degree == 0))
    weight = {key: durations.get(key) or 0 for key in internal}
    distance, previous, visited = dict(weight), {}, 0
    while queue:
        key = queue.popleft()
        visited += 1
        for target in sorted(adjacency[key]):
            candidate = distance[key] + weight[target]
            if candidate > distance[target]:
                distance[target], previous[target] = candidate, key
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)
    path, length = [], None
    if visited != len(internal):
        diagnostics.append("dependency_cycle_prevents_path_timing")
    elif any(value is not None for value in durations.values()):
        key = max(distance, key=distance.get)
        length = distance[key]
        while True:
            if key in leaves:
                path.append(key)
            if key not in previous:
                break
            key = previous[key]
        path.reverse()
    return {
        "scope": "Recorded leaf behaviors only. Interval groups require an explicit shared clock domain. Dependency path uses explicit edges and known durations only; it is not a complete workflow critical path.",
        "leaf_nodes": len(leaves), "timed_nodes": sum(v is not None for v in durations.values()),
        "interval_nodes": sum(len(v) for v in clocks.values()),
        "stages": groups, "intervals": intervals,
        "timeline": [{"clock_domain": domain, "origin_sec": min(row["started_at"] for row in rows),
                      "end_sec": max(row["ended_at"] for row in rows),
                      "rows": sorted(rows, key=lambda row: (row["started_at"], not row["is_context"], row["id"]))}
                     for domain, rows in sorted(timeline_clocks.items())],
        "unplaced_intervals": unplaced,
        "observed_dependency_path_sec": length, "observed_dependency_path": path,
        "path_duration_coverage_complete": bool(durations) and all(v is not None for v in durations.values()),
        "critical_path_sec": None,
        "longest_observed_nodes": [{"id": key, "label": leaves[key]["label"], "duration_sec": value}
                                   for key, value in sorted(((k, v) for k, v in durations.items() if v is not None), key=lambda item: (-item[1], item[0]))[:10]],
        "diagnostics": diagnostics,
    }
