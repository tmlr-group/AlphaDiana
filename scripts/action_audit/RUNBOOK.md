# Re-label the existing 120 human-audited action spans

This is the fixed-span human-alignment slice of [issue #93](https://github.com/tmlr-group/AlphaDiana/issues/93).
It uses the human-protocol v2, six-class, single-A prompt in
[`alphadiana/analysis/actions/action_prompt.md`](../../alphadiana/analysis/actions/action_prompt.md),
**not MAST error codes**.
It does not change the old human database or start full-corpus annotation.

## Human-protocol calibration v2

The v2 prompt restores the human overlap rule: **Finalization > Tool Use >
Verification > Reasoning > Planning > Understanding**, applied only when the
fixed target actually performs those functions. It clarifies:

- choosing a method versus carrying out or presenting a derivation;
- first-pass option analysis versus checking an established result;
- corrective re-reading and task-level answer commitment in context;
- visible tool interaction/results versus a proposed future call.

The six-label response schema and metric calculations are unchanged. The runner
and Python API now share the packaged prompt, request projection and response
validator. Existing frozen runs must be checked with their original checkout;
new runs also record the shared protocol implementation hash. Do not edit old
manifests to bypass the code check.
This strategy was developed using disagreements on the existing audit, so
agreement here is **development-set calibration, not independent validation**.
"Blind" below describes what the humans saw in the original UI; it does not
mean these examples were unseen during prompt development. Do not transfer a
calibration result into a claim of 90% accuracy on new data or against every
individual rater. Independent evaluation needs fresh problem/trajectory-disjoint
human annotations after the strategy is frozen.

Keep the original prompt, code checkout and run artifacts intact. **Use a new
v2 worktree and a new output directory**, including when an older run has valid
responses. The manifest rejects changed prompt/code; do not edit hashes or copy
old responses into the new run to bypass that check. The report wording now
reflects calibration and restored precedence; older frozen reports retain their
historical wording and must be interpreted with their own prompt version.

When comparing versions, verify identical reference snapshot and per-item
request hashes, and unchanged model/effort/CLI settings. Report each human,
strict-majority agreement, six-class macro-F1 and kappa separately for blind and
verify, including repaired and newly regressed items. Keep ties, missingness and
denominators unchanged. Do not remap labels, filter hard items, or rerun accepted
responses to improve agreement.

## What is being compared?

The original UI contains **120 target spans**, not 120 complete trajectories.
Each target has the exact preceding text, highlighted span and following text
that the humans could see. All three people were assigned the same 120 items.

- **Blind: 60 items.** Humans selected a category without seeing the old machine
  answer. This is the primary machine–human comparison.
- **Verify: 60 different items.** Humans saw the old classifier's answer and
  accepted or corrected it. Keep this secondary result separate.
- The source snapshot inspected on 2026-09-19 has **350 completed responses**:
  two raters completed 120 each, the third 110 (56 blind / 54 verify).
  Preparation records the actual counts at run time. Do not fill the 10 missing
  responses or drop items merely because one rater is missing.

For alignment, **freeze these old target boundaries and the old UI evidence**.
Do not apply the natural-step segmenter, ask the LLM to choose new boundaries,
or add a full trajectory/GT that the humans did not receive. The model gets no
human labels, old predictions, phase, confidence, model/harness or outcome fields.
One A call classifies one original item; independent excerpts are not invented
into one ordered trajectory. The later whole-trajectory workflow remains one
call per trajectory. This run measures fixed-span classification alignment, not segmentation or
independent generalization.

```text
Original annotation.db (read-only)
              |
       prepare: frozen snapshot
              |
       +------+-----------------------+
       |                              |
120 exact UI evidence requests   private human/legacy labels
       |                              |
GPT-5.6-sol / high / 4 workers         |
one A call per fixed span             |
       |                              |
validate + save each response          |
       +--------------+---------------+
                      |
             offline agreement
             blind / verify separately
```

## Run on a800

Use Python **3.10+** with the checkout's declared base dependencies and Codex CLI.
The audit imports the packaged action protocol. No GPU, web server or new human
annotation is needed. Work on the branch **`feat/issue93-action-human-alignment`**.
Do not mix in the issue87 failure-annotation branch.

From a checkout of `tmlr-group/AlphaDiana`, create a separate worktree:

```bash
git fetch origin feat/issue93-action-human-alignment
git worktree add ../alphadiana-action-audit-v2 origin/feat/issue93-action-human-alignment
cd ../alphadiana-action-audit-v2
```

If this v2 worktree already exists, enter it rather than creating it again.
Do not reuse or update the checkout needed to validate an older frozen run.
Record `git rev-parse HEAD` and the prompt hash; do not change code/prompt after
preparing a run.

### Network and login, once per operator/session

In the **a800 SSH/tmux shell** that will run the job:

```bash
export http_proxy=http://127.0.0.1:17890
export https_proxy="$http_proxy"
export HTTP_PROXY="$http_proxy" HTTPS_PROXY="$https_proxy"
export no_proxy="localhost,127.0.0.1,::1${no_proxy:+,$no_proxy}${NO_PROXY:+,$NO_PROXY}"
export NO_PROXY="$no_proxy"

# If codex is already installed, omit this fallback.
export CODEX_BIN=/data2/weikai/the_error_analysis_of_diana/issue93-action-audit-20260919/tooling/bin/codex
"${CODEX_BIN:-codex}" --version
"${CODEX_BIN:-codex}" login status
# Only if not logged in; complete the device-code step using YOUR account:
# "${CODEX_BIN:-codex}" login --device-auth
```

The fallback exposes CLI software only, not anyone else's login. The proxy is
on the a800 host, so no extra SSH forwarding is needed. If networking fails,
check without credentials or a model call:

```bash
curl --proxy "$https_proxy" --noproxy '' --connect-timeout 10 --max-time 25 \
  --silent --show-error --output /dev/null \
  --write-out 'CONNECT=%{http_connect} HTTP=%{http_code}\n' \
  https://auth.openai.com/.well-known/openid-configuration
```

Expected connectivity response: `CONNECT=200 HTTP=200`. This does not prove
model entitlement. Do not copy auth caches, change HOME/CODEX_HOME, disable TLS
verification, or expose the proxy publicly. See the official
[device login](https://learn.chatgpt.com/docs/auth#login-on-headless-devices) and
[non-interactive execution](https://learn.chatgpt.com/docs/non-interactive-mode) docs.

### The command to run

Choose a **new output directory owned by your account**. Set this variable once
for all commands below; do not point it at the original v1 run:

```bash
ACTION_AUDIT_RUN=/absolute/path/you/own/action-audit-human-v2
bash scripts/action_audit/run_audit.sh "$ACTION_AUDIT_RUN"
```

This reads `/data2/xuan/action_audit_handoff/annotation.db`, prepares all 120
requests, runs **GPT-5.6-sol / high / 4 workers**, checks completion and computes
agreement. It never invokes `init_twophase.py` or modifies the annotation site.
Other accounts must choose their own writable output parent.

Re-running the same command validates and skips accepted results. It does not
retry failed calls automatically. Existing analysis is checked against the
current results, not overwritten or silently accepted if incomplete. Use only
one operator per output directory; the runner enforces a file lock.

### Offline preparation or status only

These commands make **no model calls**:

```bash
python3 scripts/action_audit/audit.py prepare \
  --db /data2/xuan/action_audit_handoff/annotation.db \
  --run "$ACTION_AUDIT_RUN"
python3 scripts/action_audit/audit.py status \
  --run "$ACTION_AUDIT_RUN"
```

`prepare` refuses an existing directory. `status` exits **2** until every item
has a valid machine response (normal before execution); malformed input or
configuration exits **1**. Preserve failed attempts and inspect their receipts.
For an explicitly selected failed item, for example `Q0001`:

```bash
python3 scripts/action_audit/audit.py run \
  --run "$ACTION_AUDIT_RUN" --codex "${CODEX_BIN:-codex}" \
  --model gpt-5.6-sol --effort high --workers 4 \
  --item-id Q0001 --retry-failed
```

This authorizes one further attempt for that item, without recycling labels
or adding a B/C stage. Resume the main command afterward. Do not relabel valid
items to improve agreement. Code, prompt, CLI identity or model-setting changes
require a new run; source/reference snapshots remain frozen.

## Outputs and interpretation

| Path under the run directory | Purpose |
| --- | --- |
| `manifest.json` | Source snapshot, counts, item IDs and enforced input/code hashes |
| `reference.json` | Private original UI records, human responses and old machine labels |
| `requests/` | Exact UI evidence only; no reference labels |
| `attempts/ITEM/attempt-NNN/` | Prompt, schema, raw model output, execution events and receipt |
| `responses/ITEM.json` | Validated annotation plus its provenance receipt |
| `execution.json` | Frozen model/effort, CLI version/entrypoint hash and timeout |
| `analysis/summary.md` | Compact blind/verify results, using anonymous Human 1/2/3 labels |
| `analysis/summary.json`, `analysis/paired.csv` | Per-reference and human–human agreement, six-class macro-F1, kappa, confusion counts, majority ties, missingness and auditable pairs |

Keep all run artifacts private; do not commit/upload the database, labels,
contexts or model outputs to GitHub. Only code, constructed tests and this
runbook belong in the PR.

Interpretation rules:

- Compare new and old machine predictions against each human on the **same
  available items**. Human categories are nominal: do not compute Pearson
  correlation on category numbers, and do not collapse this task into YES/NO.
- Keep blind and verify separate. Their difference is not an estimate of a
  causal anchoring effect because they contain different items.
- Keep uncertain-but-selected human labels in the main descriptive comparison;
  also report the certain-only sensitivity. Missing responses are not NO.
  Majority references require at least two raters and a strict majority; ties
  stay unresolved, never broken using the new or old machine label.
- Macro-F1 uses all six classes, assigning zero for a class absent on both
  sides; undefined per-class rates and degenerate kappa are `null`/N/A.
- These are unweighted results on the selected audit. The UI database lacks
  population inclusion probabilities and source-trajectory IDs, so this
  implementation does not invent weights, population CIs, p-values or an
  independent sample size of 350. Source CSV access was unavailable to the
  implementation account; that does not block comparison on exact UI spans.
- Humans received the legacy priority rule; v2 restores that precedence for
  evidenced overlaps. The original v1 prompt instead used primary function
  without global precedence. Report which version was used and that v2 was
  calibrated on this audit. Old results cannot be inherited by another prompt.

The 200K input threshold remains a ceiling, not a reason to combine unrelated
items. These fixed excerpts are small; a conservative UTF-8 payload-byte bound
plus 8,192 units of headroom guards the threshold without claiming an exact
token count. Oversized fixed items fail instead of changing human boundaries.
General natural-step segmentation, 200K whole-trajectory windowing and Fig. 3
rendering remain separate work in #93, not claims of this handoff.

## Offline tests

```bash
python3 -m unittest discover -s scripts/action_audit/tests -v
```

Tests use constructed data and a fake CLI, including real subprocess execution,
timeouts, invalid outputs, tool attempts, immutable inputs, resume and metrics.
They do not establish live GPT-5.6-sol availability or annotation quality.

### Original v1 handoff checks (2026-09-19, historical)

- All 120 real requests matched the original UI text exactly; no reference or
  legacy-label fields entered a request. Maximum serialized request: 2,717
  UTF-8 bytes, plus 2,537 bytes of classifier instructions.
- The source database SHA-256 was unchanged before/after preparation. At that
  initial handoff, all 120 items were **not run**. This is historical preflight
  evidence, not the status of subsequent operator runs or the v2 prompt.
- All 23 offline tests passed on Python 3.10.6 and 3.13.12; Ruff and shell syntax
  checks passed. The shared Codex 0.153.4 supports the required execution flags
  and the 16 disabled-feature settings. Proxy connectivity returned
  `CONNECT=200 HTTP=200`.
- The original enriched CSV was inaccessible to the implementation account.
  Full source-trajectory linkage therefore remains unverified; the read-only
  UI database is sufficient for this fixed-span comparison.

The operator must still verify their own login and model access before the run.
