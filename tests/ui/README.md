# Installed dashboard browser checks

The fixture server launches the real Core dashboard. The Bombadil
specification explores job log identity, reload and cancellation. The driver
records the trace and reopened job state.

Install the candidate and the approved Core GUI wheel, then use the isolated
Python command in [Run and record](../../docs/development/validation.md#run-and-record).

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`check_evaluation_jobs.py`](check_evaluation_jobs.py) | Explore the installed Core GUI and require both job logs to be reached. |
| [`evaluation_jobs.ts`](evaluation_jobs.ts) | Source for evaluation jobs; invoked by the adjacent runtime or build recipe. |
| [`serve_evaluation_fixture.py`](serve_evaluation_fixture.py) | Serve Core's real dashboard with one controllable local job worker. |

## Running and maintaining this scope

- Install the selected Diana and Core GUI artifacts, then launch the documented local fixture server.
- The browser driver records actual dashboard behavior and reopened job state. A source layout check cannot replace that evidence.
- Preserve trace outputs outside tracked source and report the browser/tool versions used.
- The [validation guide](../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Test ownership](../README.md).
