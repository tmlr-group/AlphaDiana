# Installation

This page covers installing AlphaDiana, optionally bringing up the ROCK
services required by selected sandboxed harnesses, and configuring the model
provider for live evaluations. The offline fixture needs no provider credentials.

For the first end-to-end evaluation, continue to [Quickstart](./quick-start.md).
For per-harness configuration, see the harness pages such as
[direct_llm](../harnesses/direct-llm.md), [openclaw](../harnesses/openclaw.md),
[opencode](../harnesses/opencode.md), and [zeroclaw](../harnesses/zeroclaw.md).

## Install the package

Use Python 3.10+ (Python 3.12 recommended) in a fresh environment. AlphaDiana
**0.2.4** declares AlphaCore **>=0.1.4,<0.2** and optional Core CLI
**>=0.2.0,<0.3**. The CLI is a separate distribution; base Diana does not
install it. [Authoritative dependencies](../../pyproject.toml)

AlphaDiana and [**AlphaCore**](https://github.com/tmlr-group/AlphaCore)
(`v0.1.5+`, including `alphacore-cli` and `alphacore-gui`) are publicly
available from GitHub and are not published on public PyPI. The public-index
package named `alphacore` (`0.0.x`) is a different project and does not satisfy
this dependency. Always install `alphacore` (and the optional CLI/GUI packages)
from `https://github.com/tmlr-group/AlphaCore` or a verified wheelhouse before
installing AlphaDiana.

### Create a clean environment

The standard public installation uses a fresh Conda environment (`python=3.12`;
a plain `python3 -m venv .venv` on Python 3.10+ also works for non-ROCK runs)
and installs `alphacore` and `alphacore-cli[evaluation]` from the public
`AlphaCore` repository before installing `AlphaDiana`:

```bash
conda create -n alphadiana python=3.12 -y
conda activate alphadiana
python -m pip install --upgrade pip

python -m pip install \
  "alphacore @ git+https://github.com/tmlr-group/AlphaCore.git" \
  "alphacore-cli[evaluation] @ git+https://github.com/tmlr-group/AlphaCore.git#subdirectory=alphacore/interfaces/cli"

git clone https://github.com/tmlr-group/AlphaDiana.git
cd AlphaDiana
python -m pip install -e ".[cli,analysis,benchmarks,agents]"
python -m pip check
```

For a reproducible text/CLI test selection from that environment, install
`pytest` and follow [the text profile](../../tests/README.md#reproducible-text-and-optional-profiles).
The broader test directories also contain separate Bio, Robotics and MiLO
profiles. Their checkout-local extension distributions and scientific extras
are listed there; the recommended text extras do not install those extensions.

To use the `dashboard` or `workspace` extras, also install `alphacore-gui`
(and `alphacore-cli[workspace]` for `workspace`) from `AlphaCore` before
installing `AlphaDiana`:

```bash
python -m pip install \
  "alphacore-gui[evaluation] @ git+https://github.com/tmlr-group/AlphaCore.git#subdirectory=alphacore/interfaces/gui" \
  "alphacore-cli[workspace] @ git+https://github.com/tmlr-group/AlphaCore.git#subdirectory=alphacore/interfaces/cli"
```

#### Optional offline or release-artifact wheelhouse

When installing offline or from a release-artifact wheelhouse, use the matching
Diana source export for examples and configs. `ALPHA_WHEELHOUSE` must be an
absolute directory containing actual compatible wheels, not an empty directory
or an unverified directory. A checked-in manifest identifies a particular
approved build, not every wheel with the same version number.

```bash
export ALPHA_WHEELHOUSE=/absolute/path/to/candidate-wheels
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install --find-links "$ALPHA_WHEELHOUSE" 'alphadiana[cli]==0.2.4'
python -m pip check
```

Ordinary third-party dependencies resolve from the configured index. For a
fully offline install, the wheelhouse must contain those dependencies too;
add `--no-index` only after preparing them.

| Goal | Requirement | Additional prerequisites |
| --- | --- | --- |
| Python fixture | `alphadiana==0.2.4` | Core >=0.1.4,<0.2; matching source export for the example. |
| CLI and saved JSON analysis | `alphadiana[cli]==0.2.4` | Core CLI >=0.2.0,<0.3 with its evaluation extra. |
| Plot exports | `alphadiana[cli,analysis]==0.2.4` | Plot/statistics dependencies and saved evidence. |
| Dashboard | `alphadiana[dashboard,analysis]==0.2.4` | Core GUI >=0.2.0,<0.3; not qualified by the CLI fixture. |
| Research workspace | `alphadiana[workspace]==0.2.4` | Core GUI >=0.2.4,<0.3 and CLI >=0.2.1,<0.3; separate workspace qualification. |
| Bio / robotics | `alphadiana[bio]==0.2.4` / `alphadiana[robotics]==0.2.4` | Same-version companion wheels and their workload dependencies. |
| OpenCode AIME walkthrough | `alphadiana[analysis,benchmarks,agents]==0.2.4` | Podman controller image, AIME data and provider; add `cli` for command examples. |
| Apollo | `alphadiana[apollo]==0.2.4` | Apollo >=0.3.0,<5.0.0.dev0 with execution API version 1. |

The current source accepts Apollo 0.3.0 and historical 4.x development builds.
The adapter still checks execution API version 1. The frozen bundle below
retains its original wheel metadata; this source change does not replace it.

Additional harness extras, executables, containers and model services are
specified in the [harness catalog](../harnesses/README.md). Installing a profile
does not qualify its external runtime. Continue with the
[offline fixture](offline-quick-start.md) before a live model evaluation.

### Run the current source checkout

From an existing AlphaDiana checkout, install `alphacore` and
`alphacore-cli[evaluation]` from `https://github.com/tmlr-group/AlphaCore`
first (or pass `--find-links "$ALPHA_WHEELHOUSE"` when using an offline
wheelhouse), then install Diana editable with your desired extras:

```bash
python -m pip install \
  "alphacore @ git+https://github.com/tmlr-group/AlphaCore.git" \
  "alphacore-cli[evaluation] @ git+https://github.com/tmlr-group/AlphaCore.git#subdirectory=alphacore/interfaces/cli"
python -m pip install -e '.[cli,analysis,benchmarks,agents]'
python -m pip check
```

This installs Diana from editable source while resolving the checkout's actual
requirements. Do not select the unrelated PyPI `alphacore` package or weaken
dependency pins. For offline or approved-bundle deployments, the bundle
installers documented under [installer entry points](../../install/README.md)
remain available as an optional path alongside `ALPHA_WHEELHOUSE`.

### Installer contract checks

The bounded source-installer tests use synthetic wheels and temporary environments.
They exercise approved input selection, editable-install constraints, and failures
before installation:

```bash
python -m pytest -q tests/integration/test_installation_entrypoints.py
```

### Optional ROCK service installation

The setup helpers install the current Diana source alongside the providers you
select. Supply the approved bundle with `ALPHADIANA_ARTIFACT_BUNDLE`; it must
contain `manifest.json` and `wheels/`. For OCI retrieval, set
`ALPHADIANA_ARTIFACT_MANIFEST` and `ALPHADIANA_ARTIFACT_REGISTRY` to the matched
approval and transport files. Select a combination compatible with the source
requirements in [pyproject.toml](../../pyproject.toml). The
setup scripts check whether the selected wheels satisfy the source and its
requested extras before replacing any installed providers.

ROCK-backed runs require Linux, Docker, Conda, and checkout-owned ROCK services.
Use Python 3.10–3.12 for this stack; its dependencies do not support Python 3.13.
The service bootstrap creates a checkout-derived Conda environment so multiple
checkouts can coexist:

```bash
# Required by quickstart's security preflight before token generation.
export OPENCLAW_GATEWAY_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
bash install/setup/quickstart.sh
source scripts/activate.sh
```

The preflight rejects public Redis/ROCK bindings and HIGH/CRITICAL findings.
Fix reported issues before rerunning. The activation script selects the
checkout-derived environment, loads ROCK ports, and sources `.env`.

The alternative `bash install/develop.sh` creates a Conda environment named by
`ALPHADIANA_ENV` (default `alphadiana`) with Python selected by
`ALPHADIANA_PYTHON` (default `3.12`), without starting ROCK services. Activate
that environment directly. It uses the same approved bundle or registry selection,
installs the CLI, analysis, benchmarks and agents extras by default. Select
`ALPHADIANA_EXTRAS=workspace` for the workspace with CLI and GUI, or set
`ALPHADIANA_EXTRAS=` for the library only. The script prepares only the Python
environment:

```bash
source "$(conda info --base)/etc/profile.d/conda.sh"
conda activate "${ALPHADIANA_ENV:-alphadiana}"
```

This standalone route does not write quickstart's `scripts/.alphadiana_env`.
For the plain virtual environment above, use `source .venv/bin/activate`.

### Serve a model with vLLM (optional)

To run against a local model, install and start vLLM. Any OpenAI-compatible
server works.

```bash
pip install vllm

CUDA_VISIBLE_DEVICES=0 python -m vllm.entrypoints.openai.api_server \
    --model /path/to/Qwen3.5-27B \
    --host 127.0.0.1 \
    --port 8000 \
    --trust-remote-code
```

Harnesses that use tool calling (`openclaw`, and the SWE / terminal-bench
agents) need the server started with `--enable-auto-tool-choice
--tool-call-parser <parser>`, where `<parser>` matches the model (for example
`qwen3_coder` for Qwen3.5, `hermes` for Qwen3). `direct_llm` does not require it.
See [openclaw](../harnesses/openclaw.md) for details.

## ROCK bring-up (for ROCK-backed configs)

`direct_llm` and host/Docker-controller OpenCode paths do **not** need ROCK.
Generic ZeroClaw still requires a live sandbox/container session. The ROCK preflight only fires
for ROCK-backed runs (`sandbox.name == 'rock'` or a gateway-autodeploy agent),
checking admin/proxy/Redis reachability and port ownership through
`alphadiana.command_api`; Core CLI owns presentation. Non-ROCK runs skip it.

`install/setup/quickstart.sh` brings these services up for you. For an already
installed checkout, the supported harness launchers are safer than assembling
the stack by hand: they allocate checkout-specific ports, bind Redis and ROCK
to loopback, start or reuse the intended Ray cluster, and inject that cluster's
GCS address into a runtime ROCK config.

```bash
source scripts/activate.sh
export OPENCLAW_GATEWAY_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export OPENAI_BASE_URL=https://provider.example/v1
export OPENAI_API_KEY="your-provider-key"
export OPENAI_MODEL_NAME="your-provider-model"

# OpenClaw ROCK control plane. The runner creates gateway sandboxes.
bash install/setup/start_openclaw.sh

# Or, for a ZeroClaw ROCK stack:
# bash install/setup/start_zeroclaw.sh
```

Both launchers read provider settings from the environment and accept no model
flags. Passing deployment options to `start_openclaw.sh` exits with status 2.

The generated allocation includes checkout-specific values such as:

| Service | Example port |
|---|---|
| Admin | 9016 |
| Proxy | 9027 |
| Redis | 20201 |
| Ray | 6388 |

For debugging the low-level sequence, first generate and load the same
checkout-local names and ports used by the launchers:

```bash
python install/setup/find_rock_ports.py --write-env scripts/.rock_ports.env
source scripts/rock_env.sh

docker start "$ROCK_REDIS_CONTAINER" 2>/dev/null || \
  docker run -d --restart unless-stopped \
    --name "$ROCK_REDIS_CONTAINER" \
    -p "127.0.0.1:${ROCK_REDIS_PORT}:6379" \
    redis/redis-stack-server:latest
```

Do not substitute `-p ${ROCK_REDIS_PORT}:6379`: without the `127.0.0.1:` host
prefix Docker publishes Redis on every interface. Do not use a fixed
`redis-stack` name either; `$ROCK_REDIS_CONTAINER` includes the user, checkout,
and path hash.

Ray must be started on `$ROCK_RAY_PORT` before admin/proxy. More importantly,
the config passed to admin and proxy must contain
`ray.address: "$ROCK_BIND_HOST:$ROCK_RAY_PORT"`. The checked-in launchers create
that runtime config before invoking `install/setup/run_rock_admin_local.py`; the base
file generated by `find_rock_ports.py` is not sufficient by itself. Use those
launchers unless you are debugging the service bootstrap itself.

Verify everything is healthy:

```bash
alphadiana env
```

All four checks should pass:

```text
  ✓ admin
  ✓ proxy
  ✓ redis
  ✓ docker
```

`alphadiana env` also checks whether the configured admin/proxy ports belong to
this checkout. If a foreign worktree owns them, regenerate ports with
`find_rock_ports.py` and restart the local services. To reclaim ports owned by
the current user:

```bash
bash install/setup/cleanup_rock_ports.sh
```

## Provider endpoints and agent gateways

Do not treat one base URL as interchangeable across every harness. There are
two different connections:

1. The **provider endpoint** is the OpenAI-compatible model API.
2. The **agent gateway** is a running OpenClaw gateway. For OpenClaw,
   `agent.config.api_base` means this gateway, not the upstream provider.

For `direct_llm`, `zeroclaw`, `opencode`, and the `terminal_bench2_*` agents,
blank provider fields are populated from these environment variables:

| Variable | Maps to agent field | Example |
|---|---|---|
| `OPENAI_BASE_URL` | `api_base` | `http://127.0.0.1:8000/v1` |
| `OPENAI_API_KEY` | `api_key` | `sk-EMPTY` (local vLLM) |
| `OPENAI_MODEL_NAME` | `model` (`model_name` for opencode / tb2 variants) | `Qwen/Qwen3.5-27B` |

Set them in your shell, or put them in a `.env` file that `scripts/activate.sh`
loads:

```bash
export OPENAI_BASE_URL=http://127.0.0.1:8000/v1
export OPENAI_API_KEY=sk-EMPTY
export OPENAI_MODEL_NAME=Qwen/Qwen3.5-27B
```

> [!NOTE] **OpenClaw auto-deploy boundary**
> For a runtime-backed OpenClaw config (`runtime`, `runtime_backend: podman`, or
> a `rock_agent_config_path` / `openclaw_config_path` pair), the loader treats
> `OPENAI_BASE_URL` as the upstream provider endpoint and deliberately leaves
> lower-case `agent.config.api_base` empty so the runner creates the gateway.
> You can therefore use the normal provider variables:
>
> ```bash
> export OPENAI_BASE_URL=https://openrouter.ai/api/v1
> export OPENAI_API_KEY="your-provider-key"
> export OPENAI_MODEL_NAME="your-provider-model"
>
> python -m alphacore_cli.evaluation.commands run configs/experiments/macro_runs/aime2026_openclaw_qwen35_27b.yaml \
>   -o run_id=endpoint_demo_openclaw_aime_t1_k1 \
>   -o benchmark.config.max_tasks=1 -o num_samples=1
> ```
>
> Set `agent.config.api_base` only when you intentionally want to connect to an
> already deployed OpenClaw gateway; pair it with `gateway_token`, not the
> provider API key.


> [!NOTE] **Use `sk-EMPTY`, not literal `EMPTY`, for local vLLM**
> The config validator (`alphadiana/workflows/config/validator.py`,
> `ConfigValidator`) treats `None`, the empty string, the case-insensitive literal
> `EMPTY`, and a string that is wholly an unresolved `${VAR}` placeholder as
> **missing** where a field is required. Base DirectLLM validation requires an
> endpoint and model, not an API key. Agent settings treat `EMPTY` as an
> environment-fallback sentinel. Use `sk-EMPTY` as an explicit placeholder for a
> keyless local endpoint; hosted providers require their own valid credentials.


Config values may also reference these variables directly, for example
`${OPENAI_BASE_URL}` or `${SANDBOX_ID}`. They are expanded from the shell during
loading; an unresolved placeholder degrades to an empty string rather than
leaking the literal `${VAR}` text.

## Verify the install

Run a config validation and a quick evaluation:

```bash
alphadiana validate configs/experiments/macro_runs/aime2026_directllm_qwen35_27b.yaml
alphadiana run configs/experiments/macro_runs/aime2026_directllm_qwen35_27b.yaml \
  -o run_id=install_check_aime_directllm_t1_k1 \
  -o benchmark.config.max_tasks=1 \
  -o num_samples=1
```

`validate` prints `Config is valid.` on success and exits non-zero with
`  - <error>` lines otherwise. A completed run writes scored records under
`output_dir` (default `./results`); results are persisted through the result
store at `alphadiana/results/store.py`. Regenerate a markdown report
from existing run files with:

```bash
alphadiana report results/
```

## Where things live

| Component | Path |
|---|---|
| CLI entry point | Core `alphacore_cli.evaluation`; Diana compatibility console `alphadiana` and module `python -m alphacore_cli.evaluation.commands` |
| Public command operations | `alphadiana.command_api` (version 1) |
| Config dataclass + loader | `alphadiana/workflows/config/experiment_config.py` (`ExperimentConfig`) |
| Config validator | `alphadiana/workflows/config/validator.py` (`ConfigValidator`) |
| Annotated core config shape | `configs/schema.yaml` |
| Harness implementations | `alphadiana/harness/` (`direct_llm/agent.py`, `openclaw/`, `opencode/`, `zeroclaw/`) |
| Result store | `alphadiana/results/store.py` |

## Next steps

- [Quickstart](./quick-start.md) — run your first evaluation end to end.
- [direct_llm](../harnesses/direct-llm.md) — single-turn baseline, no sandbox.
- [openclaw](../harnesses/openclaw.md) — gateway, ROCK, and Podman runtime paths.
- [zeroclaw](../harnesses/zeroclaw.md) — sandbox/container execution and ROCK auto-deploy modes.
- [opencode](../harnesses/opencode.md) — host, Docker, Podman, and SWE task-container modes.

## Bio and robotics extensions

Install the same release of Diana and its companion wheels to use their
existing imports and benchmark keys. When the matching wheels are in your
index or wheelhouse, the historical extras `alphadiana[bio]` and
`alphadiana[robotics]` select the companions.

To build the three wheels from a clean checkout or source export, run:

```sh
python -m pip wheel --no-deps --wheel-dir dist . ./extensions/bio ./extensions/robotics
```

Install Diana and any needed companions from that wheelhouse with the approved
Core dependency set. See [extension owners](../../extensions/README.md) for
their registry entry points and workload documentation.
