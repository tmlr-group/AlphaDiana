# Versioned evaluation campaigns

A campaign expands independent agent configurations into ordinary Diana runs.
Every variant owns its configuration and output identity. Common data, scorer,
environment and execution settings live in `defaults`; variants replace selected
defaults. Python and YAML use the same configuration resolver.

```python
import json
from pathlib import Path
import alphadiana as ad

agents = [
    ad.agent(
        "opencode", version="comparison-v1", opencode_version=version,
        controller_mode="podman",
        prepared_runtime=json.loads(Path(f"runtime-{version}.json").read_text()),
        model="custom/my-model", api_base="${OPENAI_BASE_URL}",
        api_key="${OPENAI_API_KEY}", capture_logprobs=False,
    )
    for version in ("1.3.2", "1.3.3")
]
plan = ad.campaign(
    agents, campaign_id="opencode-comparison",
    data=ad.dataset("custom", problems=[
        {"id": "addition", "problem": "What is 1+1?", "answer": "2"},
    ]),
    scorer=ad.scorer.create("numeric"), output_dir="./results",
    num_samples=3, max_concurrent=4, max_concurrent_attempts=2,
    strict_report=True,
)
print(plan.summary())            # Six expected samples, without execution.
plan.save("campaign-plan.json") # Private frozen execution inputs.
summaries = plan.run()
analysis = ad.analyzer(plan.artifacts()).compute()
```

Prepare software receipts using [OpenCode preparation](../harnesses/opencode.md).
`agent.version` retains its deployment-label meaning. `opencode_version` selects
the actual package. Each scored OpenCode result records the observed CLI version.

The [YAML example](../../configs/examples/opencode_campaign.yaml) uses two
preinstalled images. Set its endpoint and immutable image variables before planning.
To consume a receipt, replace `controller_image` with the full `prepared_runtime`
mapping. The two fields are mutually exclusive.

```sh
alpha-eval campaign-plan configs/examples/opencode_campaign.yaml --output campaign-plan.json
alpha-eval campaign-run campaign-plan.json --frozen
# Resolve YAML and immediately execute its plan:
alpha-eval campaign-run configs/examples/opencode_campaign.yaml
```

These commands require matching Core CLI and Diana provider capabilities.
The historical `alpha-eval-campaign` script interface remains available.

## Identity and execution

A stable variant digest covers resolved experiment inputs: harness, named versions,
model/provider settings, requests, prompts, skills, task selection, scorer, samples,
budgets and memory policy. Output location and credential values are excluded.
Preparation cache-hit flags and timing do not change semantic identity. Run IDs
include campaign and variant identity. Duplicate semantic variants, explicit IDs
and output destinations fail before dispatch.

Four variants, 100 tasks and three samples produce 1,200 expected samples.
External populations requiring loading are reported as unresolved. Benchmark
selection values can differ from canonical task IDs and loader ordering; those
populations bind after loading. Retries remain
under their original sample key. `plan.runs` retains expected task IDs; sample
membership crosses those IDs with `range(num_samples)`.

Before dispatch, Runner binds actual loaded task content and available runtime
identity under its existing run lease. Exact restarts reuse committed samples.
Changed content or runtime identity refuses saved-score reuse. Unknown worker
outcomes retain existing AttemptAuthority recovery rules. A new campaign ID
starts a separate execution.

Pinned OpenCode supplies an immutable runtime identity and verifies the executable
before model use. Other adapters retain their runtime contracts. An adapter
without `execution_identity()` records status `unavailable` in its private
admission binding; configure immutable runtime inputs for those adapters.

Pi campaigns use the adapter's `campaign_execution_identity()` to exclude
credential environment bindings. Ordinary Pi runs retain their published
identity format, so existing complete and partial checkpoints resume with the
same configuration. Adapters without this hook use `execution_identity()`.

One shared limiter bounds active attempts across all campaign dispatchers.
Each run's concurrency and stateful-memory restrictions also apply. Retry backoff
releases the shared slot. Cancellation stops waiting admissions and drains
active Runner work through existing cleanup. Unrelated resources are untouched.

Frozen execution files contain protected input content and credential environment
references. They are written with owner-only permissions. Use `${ENV_NAME}` for
credentials in agent, scorer and environment config; raw values are rejected.
Credential rotation preserves identity. Public settings resolve at planning time
and remain fixed in the saved plan. The printed summary contains IDs and counts.

## Evidence and comparison

### Native comparison and gates

The scoped `experiment.population` operation and native Studio gate selectors
reopen saved campaign runs, including runs created by the existing Python/CLI
campaign API. No experiment launch is required to inspect their population.

```python
from alphadiana.analysis import Campaigns

analysis = ad.analyzer(plan.artifacts(), plugins=[Campaigns()]).compute()
variants = analysis["analyses"]["campaigns"]["tables"]["variants"]
```

The native API, Analyzer plugin and GUI use one projection of `RunStatistics`
and canonical usage measurements. Every variant retains its campaign/variant ID,
configuration digest, recorded runtime identity and checked admission binding.
Observed executable versions come from the saved installation receipts, separately
from declared deployment labels. A missing binding or unavailable runtime identity
keeps a prospective passing campaign gate in `incomplete_evidence`.

Population fields distinguish planned samples, attempted sample keys, published
terminal outcomes (including failures), valid official scores and retained attempt
records. Retries do not enlarge the task/sample denominator. Missing setup/results
and verifier failures remain explicit. Resource coverage refers to canonical latest
samples; a known zero is retained, and missing measurements include coverage and
known subtotals. This projection does not turn per-sample measurements into a
complete physical campaign bill.

Comparisons pair exact task/sample identities and retain separate versions.
Native approval freezes the source/manifest and campaign-binding digests. Changing
the binding invalidates an existing approval. Source rows and official scores stay
unchanged. Canonical machine decisions use exits 0/pass, 1/quality regression,
2/incomplete or stale evidence and 3/execution or scoring failure. The CLI consumes
the producer's explicit code; its fallback for older providers remains available.

The local qualification uses actual OpenCode 1.3.2/1.3.3 executables and a scripted
HTTP/SSE provider for one toy task. Both variants retain valid numeric scores,
separate observed versions, one output token each and recorded durations. Offline
Analyzer/native comparison and exact restart add zero provider requests. Actual
Chromium opens those saved versions and their approved gate at desktop and 390px
widths. These are software/runtime checks with constructed model responses.

Each run writes normal result JSONL, attempt receipts, task manifest and summary.
The manifest retains campaign/variant IDs, configuration digest, task/sample
population and available runtime identity. The private `campaign_binding.json`
binds task-content and runtime digests at admission.

`plan.artifacts()` feeds existing runs to Analyzer with distinct sources, score
validity, coverage and resource measurements. Reopening artifacts requires zero
solver calls. Missing artifacts raise a missing-file error. Execution failures
and invalid scores remain explicit. Campaign CLI commands return nonzero for
failed setup, strict coverage failure or a run without valid scored results.
The broader #155 evaluator and regression-gate scope remains in that issue.

Historical repeated benchmark/harness templates now receive a stable template
suffix in their run/script names. Unique templates retain old run IDs. Update
references to formerly colliding script names. Duplicate concrete script
destinations fail before writes.


Configured `agent_md_path` content is frozen into `agent_md_content` when planning.
Configured `skill_folder` files are embedded in the private plan (up to 64 MiB
and 4096 regular files). Execution materializes a private copy under the run lease
and removes that copy after the agent drains. Later edits to the source prompt or
skill folder do not change the saved plan. Planning again after an edit selects a
new semantic variant. Skill trees with symlink entries require a regular-file copy.
Campaign execution applies the existing ROCK service-ownership gate to every
variant before starting any Runner.


Scorer-owned `resolve_config` freezes public environment defaults before identity
is derived. The LLM judge records its resolved model and endpoint; credentials
remain environment references and can be provided after offline planning.
Custom scorers with environment defaults implement the same hook.

Benchmark-owned `campaign_task_identity` adds consumed inputs that are external
to task objects. Terminal-Bench uses its existing verifier digest so editing
`tests/test.sh` refuses both complete and partial checkpoint reuse. Custom
file-backed benchmarks contribute their execution/verifier digests through that
hook. These checks run under the existing run lease before completed samples
are selected.

Eager runtime capacity is divided among simultaneous variants before pools are
created. Its aggregate stays within the campaign capacity. The shared attempt
limiter also bounds actual solver attempts and their retry admissions.


Credential environment names ending in `_TOKEN` retain references, including
`GITHUB_TOKEN`. Ordinary tokenizer settings such as `eos_token` and `max_tokens`
remain semantic inputs. OpenClaw's explicit active, standby and replacement
allocations also obey the campaign capacity; uncertain resource cleanup stops
new allocations in that pool.
