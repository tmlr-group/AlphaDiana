# Release document selection

The current release is AlphaDiana 0.2.4. Public GitHub source installation
(installing `AlphaCore` before `AlphaDiana`) and optional wheelhouse paths are
documented in [installation](../getting-started/installation.md#install-the-package).
This guide selects local release candidates; it does not publish a repository,
package or documentation site.

## Content boundaries

| Content | Public source | Documentation navigation | sdist | Wheel |
| --- | --- | --- | --- | --- |
| User guides, public interfaces, configuration and experiment recipes | Keep | Route to the canonical guide | Keep | Metadata README only |
| Package directory README and contributor/test instructions | Keep | Link from the relevant owner | Keep applicable source references | Keep declared package data |
| Bio / robotics guides | Keep under the extension owner | Core links to companion docs | Keep extension source | Companion resources in their own wheel |
| `.agents/`, `.github/`, `.claude/`, `SKILLS.md`, root `AGENTS.md` / `CLAUDE.md` | Exclude | Exclude | Exclude | Exclude |
| `docs/validation/` dated records, JSON and historical deployment | Exclude; retain in dev | Exclude | Exclude | Exclude |
| Runtime prompt, research skill and harness skill/reference assets | Keep | Link to original owner | Keep | Keep |
| LICENSE / NOTICE, component licenses and provenance | Keep with component | Link where relevant | Keep | Keep applicable notices/resources |

The development repository retains all internal tools and historical records.
`.gitattributes` controls `git archive` exports. `MANIFEST.in` independently
excludes internal documents after recursive includes. Wheel selection remains
owned by `pyproject.toml` and each companion's packaging metadata. A GitHub
snapshot of the **dev** branch still contains development records; obtain the
selected public tree using the export command below. A future public repository
must import that selected tree through its authorized publication process.

A documentation site should use the public `docs/README.md` navigation from the
selected source tree and the linked config/extension/package references. No site
builder or deployment is introduced here. Navigation is not an artifact filter.

## Canonical document owners

| Topic | Current owner | Development retention |
| --- | --- | --- |
| Install and dependency availability | [Installation](../getting-started/installation.md) | The exact approved combination stays immutable in `artifacts/`; a new candidate needs its own artifact evidence |
| Execution and reopening | [Python API](../getting-started/python-api.md) | Original API history in Git |
| Measurements, model judgments, figures and plugins | [Saved-run analysis](../analysis/saved-run-analysis.md) | Original API history in Git |
| KV Auditor function | [KV Auditor](../benchmarks/kv-auditor.md) | Dated evidence stays at `docs/validation/auditor.md` |
| Native ownership and protected generation | [Native harness](../harnesses/native-podman.md) | Original process/isolation Markdown and JSON remain paired in dev |
| Snapshot boundary and replay | [Harbor replay](../harnesses/harbor-verifier-replay.md) | Original Diana 0.1.1 record stays in dev |
| Live smoke, receipts and saved readback | [Validation](validation.md#bounded-live-execution-and-saved-result-readback) | Provider-specific three-task campaign stays in dev |
| Podman prerequisites and guards | [Runtime readiness](../harnesses/podman-runtime-readiness.md) | [Contributor checks](../contribution/runtime-followups.md) link to that owner |
| TB2 and FlashInfer usage | [TB2](../benchmarks/terminal-bench-2.md), [FlashInfer](../benchmarks/flashinfer-bench.md) | Complete prior pages at `docs/validation/*-history-20261127.md` |
| Configuration validation | [Method](../configuration/release-validation.md) | Original current/August counts at `docs/validation/configuration-history-20261127.md` |
| Observation deployment | [Observation lifecycle](../workspaces/native-observation-lifecycle.md) | Old optional-engine page moved to `docs/validation/historical-observation-storage.md` |
| Experiment reproduction | [Canonical experiments](../../configs/experiments/README.md) | Legacy macro/micro YAML stays byte-identical; old READMEs route to canonical owners |

The runtime prompt, workspace skill and harness skill paths are unchanged.
Skill staging excludes only Diana's marked directory-guide READMEs; upstream
reference READMEs remain model inputs. The Anthropic bundle's component-specific
license declarations, including source-available office/PDF components, remain intact.

## Build and inspect a frozen candidate

Use a clean committed candidate, Python with `build`, and fresh output paths
outside the checkout. The commands build a wheel **from the sdist** by default,
so source packaging must carry all runtime resources. Build companion artifacts
independently; installing the core wheel alone does not install Bio or robotics.

```bash
export RELEASE_EVIDENCE=/absolute/new-release-evidence
mkdir -p "$RELEASE_EVIDENCE"
git rev-parse HEAD > "$RELEASE_EVIDENCE/candidate.txt"
git archive --format=tar --prefix=AlphaDiana/ HEAD > "$RELEASE_EVIDENCE/source.tar"
python -m build --outdir "$RELEASE_EVIDENCE/dist"
python -m build --outdir "$RELEASE_EVIDENCE/bio" extensions/bio
python -m build --outdir "$RELEASE_EVIDENCE/robotics" extensions/robotics
python scripts/validation/check_release_documents.py \
  --source "$RELEASE_EVIDENCE/source.tar" \
  --sdist "$RELEASE_EVIDENCE"/dist/alphadiana-*.tar.gz \
  --wheel "$RELEASE_EVIDENCE"/dist/alphadiana-*.whl \
  --wheel "$RELEASE_EVIDENCE"/bio/alphadiana_bio-*.whl \
  --wheel "$RELEASE_EVIDENCE"/robotics/alphadiana_robotics-*.whl \
  --output "$RELEASE_EVIDENCE/document-audit"
git diff --check
```

The audit writes one disposition row for each tracked document/resource text,
plus the actual source, sdist and wheel file lists. Its owner column names the
nearest directory index; the migration table above identifies canonical bodies.
It checks local Markdown file/anchor links in the public tree, internal exclusions,
and runtime text inclusion. Upstream skill links and external URLs are explicitly
outside that link check. Review external destinations separately and report access
failures without treating permissions failures as missing files.

Install the actual wheels non-editable in a fresh environment with compatible
Core/CLI artifacts. Outside the checkout, run the
[offline fixture and analyzer](../getting-started/offline-quick-start.md), dependency
checks, runtime skill staging and packaged-resource tests. Load the analysis
prompt and research workspace skill through their real consumers. Record module
origins, commands, results, artifact identities and any skipped profiles. Source
file inventories do not establish runtime behavior or public availability.
