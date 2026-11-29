"""Export the same deterministic delivered-evidence report used by inspection."""

from alphadiana.analysis.measurements import Measurement
from alphadiana.analysis.workflow import load_executions


class DeliveredObservations:
    name = "delivered_observations"

    def measure(self, artifacts):
        summaries, tools, supplied, reports, coverage = [], [], [], [], {}
        for source in artifacts:
            history, complete, diagnostics = load_executions(source)
            for index, record in enumerate(history):
                graph = source.information_flow(record)
                report = graph.get("inspection")
                identity = {
                    "run": source.path.stem,
                    "execution_index": index,
                    **graph["identity"],
                }
                if report is None:
                    diagnostics.extend(graph["coverage"]["diagnostics"])
                    diagnostics.append(
                        f"execution {index}: no retained Bio observation report"
                    )
                    continue
                reports.append({**identity, "report": report})
                summaries.append(
                    {
                        **identity,
                        **{
                            key: report[key]
                            for key in (
                                "model_calls",
                                "tool_calls",
                                "tool_status",
                                "errors",
                                "published_effects",
                                "negative_effects",
                                "zero_effects",
                                "state_summary",
                                "usage",
                            )
                            if key in report
                        },
                    }
                )
                for tool in report["tools"]:
                    tools.append(
                        {
                            **identity,
                            **{k: v for k, v in tool.items() if k != "supplied"},
                        }
                    )
                    supplied.extend(
                        {**identity, "call_id": tool["call_id"], **page}
                        for page in tool["supplied"]
                    )
            coverage[source.path.stem] = {
                "history_complete": complete,
                "diagnostics": diagnostics,
            }
        return Measurement(
            tables={
                "summary": summaries,
                "tools": tools,
                "supplied": supplied,
                "reports": reports,
            },
            coverage=coverage,
        )
