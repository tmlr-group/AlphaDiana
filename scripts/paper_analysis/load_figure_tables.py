"""Read the documented AlphaDiana paper archive into portable measurement tables.

This adapter understands the archived file schemas, not runtime model identities.
It never executes archived plotting scripts or copies their result constants.
Archive data are historical, explicitly separate from new acceptance executions.
"""

from __future__ import annotations

import ast
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from alphadiana.analysis.measurements import Figure, Measurement


class PaperFigureTables:
    name = "paper_archive"

    def __init__(self, root: str | Path):
        self.root = Path(root).expanduser().resolve()
        self.draw = self.root / "current-paper/0-shared/draw-figures"

    def measure(self, artifacts) -> Measurement:
        tables, figures, sources = {}, [], []

        def read(relative, *, csv_rows=False):
            path = self.draw / relative
            raw = path.read_bytes()
            sources.append(
                {
                    "path": str(path.relative_to(self.root)),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                }
            )
            if csv_rows:
                return list(csv.DictReader(raw.decode().splitlines()))
            return json.loads(raw)

        def add(
            name,
            rows,
            *,
            x,
            y,
            title,
            ylabel,
            kind="bar",
            group=None,
            xlabel=None,
            xscale="linear",
        ):
            tables[name] = rows
            figures.append(
                Figure(
                    name,
                    name,
                    kind,
                    x,
                    y,
                    title,
                    xlabel or x.replace("_", " "),
                    ylabel,
                    group,
                    xscale,
                )
            )

        payload = read("experiment_results/source-data/plotted_values.json")
        # Labels are extracted as literals, without importing/executing the old script.
        label_path = self.draw / "experiment_results/generate.py"
        label_raw = label_path.read_bytes()
        sources.append(
            {
                "path": str(label_path.relative_to(self.root)),
                "sha256": hashlib.sha256(label_raw).hexdigest(),
            }
        )
        labels = {}
        for node in ast.parse(label_raw).body:
            if (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
            ) and node.targets[0].id in {"MODELS", "SYSTEMS", "METRICS", "CAT"}:
                labels[node.targets[0].id] = ast.literal_eval(node.value)
        for i, matrix in enumerate(payload["macro"]):
            rows = [
                {
                    "benchmark": labels["METRICS"][k].replace("\n", " "),
                    "system": labels["SYSTEMS"][j],
                    "accuracy_percent": value,
                }
                for j, values in enumerate(matrix)
                for k, value in enumerate(values)
            ]
            add(
                f"macro_{i}",
                rows,
                x="benchmark",
                y="accuracy_percent",
                title=f"Macro accuracy: {labels['MODELS'][i]}",
                ylabel="Score (%)",
                group="system",
            )
        for i, matrix in enumerate(payload["interactive"]):
            rows = [
                {
                    "model": labels["MODELS"][j],
                    "system": "Benchmark native" if k == 0 else labels["SYSTEMS"][k],
                    "accuracy_percent": value,
                }
                for j, values in enumerate(matrix)
                for k, value in enumerate(values)
            ]
            add(
                f"interactive_{i}",
                rows,
                x="model",
                y="accuracy_percent",
                title=("SWE Mini", "Terminal-Bench 2")[i],
                ylabel="Accuracy (%)",
                group="system",
            )
        for kind in ("tool", "skill"):
            condition_names = (
                ["Default", "Tools removed"]
                if kind == "tool"
                else ["Default", "Math skill", "General skill"]
            )
            # Archived tensor layout stores pass/average pairs per AIME condition.
            columns = (
                [[0, 1], [2, 4], [3, 5]]
                if kind == "tool"
                else [[0, 1, 2], [3, 5, 7], [4, 6, 8]]
            )
            for metric, indices in zip(
                ("GPQA Avg@1", "AIME Pass@4", "AIME Avg@4"), columns
            ):
                rows = []
                for model_index, systems in enumerate(payload[kind]):
                    for system_index, values in enumerate(systems):
                        for condition, col in zip(condition_names, indices):
                            rows.append(
                                {
                                    "setting": f"{labels['CAT'][model_index]} / {labels['SYSTEMS'][system_index + 2]}",
                                    "condition": condition,
                                    "score_percent": values[col],
                                }
                            )
                add(
                    f"{kind}_{len(figures)}",
                    rows,
                    x="setting",
                    y="score_percent",
                    title=f"Matched {kind} intervention: {metric}",
                    ylabel="Score (%)",
                    group="condition",
                )
        reads = [
            {
                "setting": key.rsplit("|", 1)[0],
                "skill": key.rsplit("|", 1)[1],
                "read_percent": value,
            }
            for key, value in payload["skill_reads"].items()
        ]
        add(
            "skill_reads",
            reads,
            x="setting",
            y="read_percent",
            title="Skill library access",
            ylabel="Read rate (%)",
            group="skill",
        )
        memory = [
            {"system": system, "condition": condition, "accuracy_percent": value}
            for system, rows in payload["memory"]
            for condition, value, _delta in rows
        ]
        add(
            "memory",
            memory,
            x="system",
            y="accuracy_percent",
            title="Memory retention policies",
            ylabel="Avg@4 (%)",
            group="condition",
        )
        for scope, systems in payload["curves"].items():
            for i, (system, series) in enumerate(systems.items()):
                # Cross-rollout source has one series; cross-task has memory/baseline.
                if series and isinstance(series[0], (int, float)):
                    series = [series]
                series = [
                    values if isinstance(values, list) else [values] * len(series[0])
                    for values in series
                ]
                # Each source series is retained separately; never average memory histories.
                rows = [
                    {
                        "step": j + 1,
                        "series": "Memory" if k == 0 else "Default",
                        "accuracy_percent": value,
                    }
                    for k, values in enumerate(series)
                    for j, value in enumerate(values)
                ]
                add(
                    f"memory_curve_{scope.lower()}_{i}",
                    rows,
                    x="step",
                    y="accuracy_percent",
                    title=f"{scope}: {system}",
                    ylabel="Accuracy (%)",
                    kind="line",
                    group="series",
                )
        for scope in ("macro", "micro"):
            data = read(f"efficiency/data/{scope}_summary.json")
            by_model = defaultdict(list)
            for row in data["summary"]:
                by_model[row["model"]].append(
                    dict(row, setting=f"{row['benchmark']} / {row['system']}")
                )
            columns = (
                ("mean_lm_tokens_observed", "mean_wall_s")
                if scope == "macro"
                else ("tokens_per_solved_attempt", "unsuccessful_token_pct")
            )
            for i, (model, rows) in enumerate(by_model.items()):
                for column in columns:
                    add(
                        f"efficiency_{scope}_{i}_{column}",
                        rows,
                        x="setting",
                        y=column,
                        title=f"{model}: {column.replace('_', ' ')}",
                        ylabel=column.replace("_", " "),
                    )
        action = read("action_results/data/summary.json")
        grouped = defaultdict(list)
        for cell in action["cells"]:
            grouped[(cell["model"], cell["benchmark"])].append(cell)
        for i, ((model, benchmark), cells) in enumerate(grouped.items()):
            rows, edges = [], []
            for cell in cells:
                group = f"{cell['harness']} / {cell['outcome']}"
                rows.extend(
                    {"action": label, "count": count, "setting": group}
                    for label, count in cell["counts"].items()
                )
                edges.extend(
                    {
                        "source": a,
                        "target": b,
                        "count": cell["transitions"][j][k],
                        "setting": group,
                    }
                    for j, a in enumerate(action["labels"])
                    for k, b in enumerate(action["labels"])
                )
            add(
                f"actions_{i}",
                rows,
                x="action",
                y="count",
                title=f"{model} / {benchmark}: pooled actions",
                ylabel="Annotated actions",
                group="setting",
            )
            add(
                f"transitions_{i}",
                edges,
                x="target",
                y="source",
                title=f"{model} / {benchmark}: transitions",
                ylabel="Previous action",
                xlabel="Next action",
                kind="heatmap",
                group="setting",
            )
        entropy = read("entropy-data/post_tool_entropy.json")
        for i, cell in enumerate(entropy):
            aggregate = cell["aggregate"]
            rows = []
            for prefix, outcome in (("c", "correct"), ("w", "incorrect")):
                for j, (total, count) in enumerate(
                    zip(aggregate[prefix + "_sum"], aggregate[prefix + "_cnt"])
                ):
                    if count:
                        rows.append(
                            {
                                "token_offset": aggregate["edges"][j],
                                "entropy_nats": total / count,
                                "outcome": outcome,
                                "observed_tokens": count,
                            }
                        )
            add(
                f"post_tool_entropy_{i}",
                rows,
                x="token_offset",
                y="entropy_nats",
                xlabel="Archived trajectory token position",
                title=f"{cell['model']} / {cell['benchmark']} / {cell['harness']}",
                xscale="log",
                ylabel="Top-K entropy (nats)",
                kind="line",
                group="outcome",
            )
        scatter = read("entropy-data/entropy_token_scatter.csv", csv_rows=True)
        grouped_scatter = defaultdict(list)
        for row in scatter:
            grouped_scatter[(row["model"], row["benchmark"])].append(
                {
                    "tokens": int(row["n_tokens"]),
                    "entropy_nats": float(row["mean_entropy"]),
                    "setting": row["harness"]
                    + (" / correct" if row["correct"] == "1" else " / incorrect"),
                    "task_id": row["task_id"],
                    "sample": row["sample"],
                }
            )
        for i, ((model, benchmark), rows) in enumerate(grouped_scatter.items()):
            add(
                f"entropy_scatter_{i}",
                rows,
                x="tokens",
                y="entropy_nats",
                kind="scatter",
                title=f"{model} / {benchmark}: entropy and length",
                ylabel="Top-K entropy (nats)",
                group="setting",
            )
        error_rows = read("../figures/error_analysis/trace_labels.csv", csv_rows=True)
        grouped = defaultdict(list)
        for row in error_rows:
            grouped[(row["model"], row["benchmark"])].append(row)
        for i, ((model, benchmark), rows) in enumerate(grouped.items()):
            codes = [
                key
                for key in rows[0]
                if key.startswith(("SD-", "RC-", "TE-", "VF-", "OR-"))
            ]
            systems = sorted({row["harness"] for row in rows})
            incidence = []
            for system in systems:
                selected = [row for row in rows if row["harness"] == system]
                incidence.extend(
                    {
                        "code": code,
                        "system": system,
                        "incidence_percent": 100
                        * sum(int(row[code]) for row in selected)
                        / len(selected),
                        "annotated_traces": len(selected),
                    }
                    for code in codes
                )
            add(
                f"error_incidence_{i}",
                incidence,
                x="code",
                y="incidence_percent",
                title=f"Overlapping error labels: {model} / {benchmark}",
                ylabel="Annotated traces (%)",
                group="system",
            )
        return Measurement(
            tables,
            figures,
            {
                "historical": True,
                "sources": sources,
                "interpretation": "Conceptual renderings of archived measurements; not new execution evidence.",
            },
        )
