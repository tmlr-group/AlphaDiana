"""Project canonical evaluator/gate evidence and exact case/experiment links."""

import json

from alphadiana.results.review import contracts


def assessment_facts(store, query, check):
    facts, provenance = [], []
    source_bytes = 0
    kind = (
        "evaluation" if query["population"] == "evaluator_scores" else "gate_decision"
    )
    with store._read() as db:
        if kind == "evaluation":
            row = db.execute(
                "SELECT body FROM rubrics WHERE id=?", (query["rubric_id"],)
            ).fetchone()
            if row is None:
                raise FileNotFoundError("rubric is unavailable")
            rubric = json.loads(row["body"])
            dimensions = {d["name"]: d for d in rubric["dimensions"]}
            if query["dimension"] not in dimensions:
                raise ValueError("dimension does not belong to the selected rubric")
            if (
                dimensions[query["dimension"]]["type"] not in {"numeric", "boolean"}
                and query["aggregation"] != "count"
            ):
                raise ValueError("text/categorical dimensions support count only")
        records = db.execute(
            "SELECT DISTINCT id FROM objects WHERE kind=? ORDER BY id", (kind,)
        )
        for index, row in enumerate(records):
            check()
            if index >= 100000:
                raise ValueError("monitoring population exceeds 100000 observations")
            revision = store._object(db, kind, row["id"])
            body = revision["content"]
            source_bytes += len(contracts.canonical(body).encode())
            if source_bytes > 64 * 1024 * 1024:
                raise ValueError("monitoring sources exceed the 64 MiB profile")
            if kind == "evaluation":
                if (
                    body["rubric_id"] != query["rubric_id"]
                    or body["dimension"] != query["dimension"]
                ):
                    continue
                score = body["score"]
                contracts.assessment(
                    {query["dimension"]: score},
                    {**rubric, "dimensions": [dimensions[query["dimension"]]]},
                )
                source = body["source"]
                fact = {
                    "source": source,
                    "run": source["run_id"],
                    "task_id": body["request"]["task_id"],
                    "value": score.get("value")
                    if score["state"] == "present"
                    else None,
                    "value_state": score["state"],
                    "state": body["state"],
                    "evaluation_id": revision["id"],
                    "evaluator": body["definition"]["id"],
                    "definition": body["definition"],
                    "recorded": body.get("created_at"),
                    "execution": None,
                    "accepted": None,
                }
            else:
                decision = body["decision"]
                comparison = decision.get("comparison", {})
                candidates = comparison.get("per_case", [])
                value = (
                    1
                    if query["metric"] == "decisions"
                    else comparison.get("coverage")
                    if query["metric"] == "coverage"
                    else 1
                    if decision["state"] == "pass"
                    else 0
                    if decision["state"]
                    in {"quality_regression", "critical_regression", "fail"}
                    else None
                )
                fact = {
                    "source": {"decision_id": revision["id"]},
                    "run": decision["candidate"],
                    "task_id": "gate:" + revision["id"],
                    "value": value,
                    "state": decision["state"],
                    "gate": decision["policy"]["id"],
                    "decision_id": revision["id"],
                    "policy": decision["policy"],
                    "candidate_sources": [c["candidate_source"] for c in candidates],
                    "recorded": body["recorded_at"],
                    "execution": None,
                    "accepted": None,
                }
            facts.append(
                {"agent": kind, "environment": "native", "release": "unknown", **fact}
            )
            provenance.append(
                {
                    "kind": kind,
                    "id": revision["id"],
                    "version": revision["version"],
                    "sha256": revision["sha256"],
                }
            )
    return facts, provenance


def related_work(store, facts, check):
    by_source, by_run = {}, {}
    source_bytes = 0
    for fact in facts:
        by_source.setdefault(contracts.digest(fact["source"]), []).append(fact)
        for source in fact.get("candidate_sources", []):
            by_source.setdefault(contracts.digest(source), []).append(fact)
        by_run.setdefault(fact["run"], []).append(fact)
        fact["related_cases"], fact["related_experiments"] = [], []
    if not facts:
        return
    with store._read() as db:
        frozen_cases = {}
        for fact in facts:
            check()
            binding = fact.get("case_binding")
            if not binding or not binding["freeze_id"]:
                continue
            freeze_id = binding["freeze_id"]
            if freeze_id not in frozen_cases:
                row = db.execute(
                    "SELECT body FROM freezes WHERE id=?", (freeze_id,)
                ).fetchone()
                if row is None:
                    frozen_cases[freeze_id] = {}
                else:
                    source_bytes += len(row["body"].encode())
                    if source_bytes > 64 * 1024 * 1024:
                        raise ValueError("related evidence exceeds the 64 MiB profile")
                    frozen = json.loads(row["body"])
                    if contracts.digest(frozen) != freeze_id:
                        raise ValueError("Frozen case content changed")
                    frozen_cases[freeze_id] = {
                        (case["id"], case["version"]): {
                            k: case[k] for k in ("id", "version", "name")
                        }
                        for case in frozen["cases"]
                    }
            related = frozen_cases[freeze_id].get((binding["id"], binding["version"]))
            if related is not None:
                fact["related_cases"].append(related)
        for index, row in enumerate(
            db.execute("SELECT body FROM cases ORDER BY id,version")
        ):
            check()
            if index >= 100000:
                raise ValueError("related case population exceeds 100000 revisions")
            case = json.loads(row["body"])
            source_bytes += len(row["body"].encode())
            if source_bytes > 64 * 1024 * 1024:
                raise ValueError("related evidence exceeds the 64 MiB profile")
            if case["source"] is not None:
                for fact in by_source.get(contracts.digest(case["source"]), []):
                    related = {
                        "id": case["id"],
                        "version": case["version"],
                        "name": case["name"],
                    }
                    if related not in fact["related_cases"]:
                        fact["related_cases"].append(related)
        for index, row in enumerate(
            db.execute("SELECT DISTINCT id FROM objects WHERE kind='experiment'")
        ):
            check()
            if index >= 100000:
                raise ValueError("related experiment population exceeds 100000 objects")
            experiment = store._object(db, "experiment", row["id"])
            source_bytes += len(contracts.canonical(experiment).encode())
            if source_bytes > 64 * 1024 * 1024:
                raise ValueError("related evidence exceeds the 64 MiB profile")
            for run in experiment["content"]["runs"]:
                for fact in by_run.get(run["run_id"], []):
                    fact["related_experiments"].append(
                        {
                            "id": experiment["id"],
                            "version": experiment["version"],
                            "name": experiment["content"]["name"],
                        }
                    )
