# Dashboard

AlphaCore GUI provides a local React and FastAPI application over Diana dashboard API version 1 for launching and
monitoring evaluations without editing YAML by hand. It can browse saved runs,
inspect task trajectories, compare runs, analyze saved evidence, follow job logs,
and manage supported ROCK sandbox workflows.

The dashboard is a local operations interface, not the repository documentation
or the runner's `status/dashboard.txt` terminal-status artifact.

| Create an evaluation | Inspect results |
|---|---|
| ![Create an evaluation](assets/dashboard-create.png) | ![Inspect evaluation results](assets/dashboard-results.png) |

## Install

Install Core, Diana and `alphacore-gui[evaluation]` from a validated system
combination. From the Diana checkout, install the domain and analysis extras:

```bash
source .venv/bin/activate
# Use the approved offline bundle; omit this variable for authenticated GHCR retrieval.
export ALPHADIANA_ARTIFACT_BUNDLE=/absolute/path/to/approved-bundle
source install/setup/system_wheels.sh
install_alpha_system_wheels dashboard python -m pip
python -m pip install --constraint "$PIP_CONSTRAINT" -e '.[dashboard,analysis]'
alpha-evaluation-dashboard --results-dir ./results --configs-dir ./configs
```

Open `http://127.0.0.1:8000`. The GUI wheel includes built assets and does not need
Node at runtime. `--port`, `--dotenv`, `--results-dir` and `--configs-dir` provide
explicit startup settings. Help works without importing a business provider.
The GUI does not require Diana's `cli` extra. Add it separately for the
`alphadiana` operator commands. An installed wheel outside the source checkout
should always receive explicit results and configuration directories; the
checkout's top-level recipe files are not part of the library wheel.

## Development and compatibility

The canonical frontend now lives in `AlphaCore/apps/gui/evaluation-frontend`.
Use its preserved npm lockfile with `npm ci`; `npm run build` writes packaged
assets under `apps/gui/src/alphacore_gui/evaluation/web`. The independent GUI
package owns FastAPI routes; `alphadiana.evaluation_service.api` owns state, credentials,
resume rules, result loading and analysis operations.

The checkout launcher `alphadiana/dashboard/run.sh` forwards to the Core launcher.
Its default development mode needs an editable Core GUI checkout (or explicit
`ALPHACORE_GUI_FRONTEND_DIR`); `--prod` serves packaged assets without rebuilding.
It preserves checkout result/config paths, ROCK settings, Python selection and
next-available-port behavior. The legacy ASGI path
`alphadiana.dashboard.backend.main:app` also forwards to Core.

Both launchers bind the backend to `127.0.0.1`. The application has no
authentication layer; do not expose it through an unauthenticated public proxy.

## Data and runtime configuration

By default, the launcher reads and writes the checkout's `results/` and
`configs/` directories. Override those locations before launch when needed:

```bash
export ALPHADIANA_RESULTS_DIR=./results
export ALPHADIANA_CONFIGS_DIR=./configs
```

The run list is rebuilt from saved result JSONL files. Job metadata and logs are
persisted under the results directory. After a backend restart, job history is
restored and formerly active jobs are marked `interrupted`; their old worker
processes do not resume automatically. Use the Jobs page's resume flow to continue
from the saved checkpoint.

The launcher loads checkout-local ROCK port settings when available. Sandbox
deployment controls additionally require the ROCK SDK and healthy checkout-owned
ROCK services; browsing DirectLLM results does not.

## Pages

- **Runs** lists saved evaluations and opens task-level details and trajectories.
- **Compare** aligns selected runs for side-by-side inspection.
- **Analyze** computes saved-run measurements, shows evidence coverage, and exports tables and figures.
- **Jobs** shows evaluations submitted through the dashboard, progress, and logs.
- **New Evaluation** creates DirectLLM or supported OpenClaw jobs from a form.
- **Sandbox controls** list, probe, and deploy supported ROCK sandboxes.

For result formats, lifecycle events, and logprob capture, see
[Observability & Proxies](./architecture/observability.md). For provider and ROCK
setup, start with [Installation](./getting-started/installation.md).

## Analyze saved runs

1. Select completed runs in **Results** and click **Analyze**, or open **Analyze** and select runs there.
2. Choose PNG, SVG, or PDF figure formats. All analyses include structured tables in `report.json` and plotted observations in `*.data.json`.
3. Click **Start analysis**. The page follows the `pending`, `computing`, and `exporting` stages.
4. Open the completed analysis to inspect figures, expand measurement tables, and read **Evidence coverage and method**.
5. Download individual files or the complete ZIP. **Analysis history** reopens previous jobs after navigation or a backend restart.

The default workflow computes performance/reliability, resource use, and token-
and request-weighted entropy through the same `ad.analyzer(paths).compute()` and
report exporter used by Python. The exported `report.json` is the canonical
report, including source paths and SHA-256 digests. The dashboard does not
recompute measurements in the browser or modify saved evidence.

Missing logprobs, absent usage, suppressed entropy bins, and missing annotation
traces remain visible in coverage. Unavailable table values read **Unavailable**.
Figures without applicable observations are grouped in **Unavailable figures**
with reasons and next steps. Runs without saved token probabilities show a
neutral explanation that entropy needs logprob capture. Available performance
and resource figures remain visible. Existing trajectories cannot recover token
probabilities; use a provider and harness that support logprob capture for a new
run. See [Logprob capture setup](./architecture/observability.md).

Empty inputs, malformed
records, missing declared sidecars, worker exits, and annotation errors produce
a failed job with an error message. Partial exports are unavailable. A measured
zero remains a numeric zero.

### Optional model annotations

Configure the backend's environment before starting the dashboard:

```bash
export ANALYSIS_MODEL=your-judge-model
export ANALYSIS_BASE_URL=https://your-provider.example/v1
export ANALYSIS_API_KEY=your-provider-key
```

The analyzer retains its Python API fallbacks (`OPENAI_MODEL`, `OPENAI_BASE_URL`,
`OPENAI_API_KEY`, and their supported aliases). Environment settings alone do
not enable annotations. Check **Generate model-based action and failure
annotations** to opt in. This sends saved evidence to the configured judge and
may incur API charges. Optional model and API-root overrides appear only while
the checkbox is enabled; credentials stay in the server environment.

Action and failure annotation tables and figures appear as additional analysis
tabs. The canonical analyzer validates responses and caches accepted annotations
under `$XDG_CACHE_HOME/alphadiana/annotations`, or `~/.cache/alphadiana/annotations`.
Judge configuration errors are rejected before a worker starts.

### Analysis HTTP interface

All paths below are relative to the backend URL. The API's OpenAPI schema is
available at `/docs`.

| Method and path | Contract |
| --- | --- |
| `POST /api/analyses` | Submit `{ "run_ids": ["run-a", "run-b"], "formats": ["png", "svg"], "judge": false }`; returns a job with HTTP 201 |
| `GET /api/analyses` | List persisted analysis jobs, newest first |
| `GET /api/analyses/{job_id}` | Read status, phase, original options, creation time, and error |
| `GET /api/analyses/{job_id}/outputs` | Return the canonical report, generated file list, and skipped-figure reasons |
| `GET /api/analyses/{job_id}/files/{name}` | View a generated file; add `?download=true` for an attachment |
| `GET /api/analyses/{job_id}/download` | Download all completed outputs as a ZIP |

`judge` defaults to `false`. Optional `model` and `base_url` require `judge: true`.
Run IDs are names under the configured results directory, not arbitrary paths.
Unknown options, empty selections, duplicate runs, and unsupported formats are
rejected. Missing runs return HTTP 404. A concurrent submission or request for
unfinished outputs returns HTTP 409. Invalid judge configuration returns HTTP
400. Runtime failures are recorded in the job, with no completed outputs.

Analysis metadata and exports live under `results/.analyses/{job_id}/`. Each
analysis runs in its own subprocess; one job runs at a time. Server shutdown
stops its worker. If the backend exits abruptly, closing its parent pipe also
stops the worker. An inherited file lock prevents another analysis from starting
until the old worker exits. Interrupted jobs remain visible for resubmission.
Use one backend process per results directory. On restart, unfinished jobs become
`interrupted` after the old worker releases its slot; completed reports and
downloads remain available. The dashboard extra requires Pydantic 2.

### Implementation ownership

| Owner | Responsibility |
| --- | --- |
| `frontend/src/pages/AnalysisPage.tsx` | Selection, options, polling, table/figure views, and downloads |
| `backend/analysis_api.py` | Analysis HTTP endpoints and HTTP errors |
| `backend/analysis_jobs.py` | Worker lifecycle, persisted status, and bounded export access |
| `alphadiana/analysis/pipeline.py` | Canonical measurement composition and optional judge lifetime |
| `alphadiana/analysis/export.py` | Canonical report and figure export |

The analysis worker is separate from evaluation jobs because it reads saved
evidence and renders reports without starting a harness, scorer, or sandbox.
