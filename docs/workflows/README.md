# Workflow guides

- [Versioned campaigns](versioned-campaigns.md) explains how to plan,
  materialize and inspect repeatable runs.
- [Workflow observability](workflow-observability.md) maps execution evidence
  to the run, task and attempt that produced it.
- [Saved Bio inspection](../../extensions/bio/docs/workflows/workflow-bio-inspection.md) explains source-bound
  navigation for retained provider evidence.

For new workflow checks, use the [validation guide](../development/validation.md).

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`versioned-campaigns.md`](versioned-campaigns.md) | A campaign expands independent agent configurations into ordinary Diana runs. |
| [`workflow-observability.md`](workflow-observability.md) | Diana parses saved evidence and computes measurements. |

## Reading and maintaining this section

- Follow the named workflow in execution order and retain the declared input identities and output artifacts.
- Keep resume and saved-evidence inspection separate from starting fresh subject execution.
- Keep detailed procedures at one canonical owner. Update local links and anchors together when moving or renaming content.
- Check selected public-source links with the [release document audit](../development/release-documents.md); navigation alone does not define package contents.

Parent guide: [AlphaDiana documentation](../README.md).
