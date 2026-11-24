# Versioned migration guides

| Change | Guide |
| --- | --- |
| Package names and ownership | [0.2 cutover](0.2-canonical-layout.md), [import removal map](0.2-import-removal-map.json), [issue 139 layout](issue-139-final-layout.md) |
| Core GUI and Diana provider boundary | [Dashboard migration](dashboard-migration.md) |
| Direct VLA execution protocols | [Native harness](direct-vla-native-harness.md), [resident runtime](resident-direct-vla.md) |

For a historical document path, keep the filename and find its current owner
below.

| Previous location or topic | Current directory |
| --- | --- |
| Top-level dashboard, research, review and workspace observation guides | [Workspaces](../workspaces/README.md) |
| Top-level BioLLM, Pertpy and saved Bio observation guides | [Analysis](../analysis/README.md) |
| Curated knowledge graphs and STATE precheck | [Benchmarks](../benchmarks/README.md) |
| Pi progress, Pi settings and response delivery | [Harnesses](../harnesses/README.md) |
| Workflow observability and saved Bio inspection | [Workflows](../workflows/README.md) |
| Dated FlashInfer reports, macOS FP8 and workflow acceptance receipts | [Validation records](../validation/README.md) |
| Command provider API | [Architecture](../architecture/command-api.md) |
| Topics readiness assessment | [Refactor records](../refactor/README.md) |

## Harness ownership and optional benchmark providers

- [Apollo harness](../../alphadiana/harness/apollo/README.md) owns text execution.
  The former `alphadiana.integrations.apollo.adapter` path resolves to the same
  class. Existing serialized names still resolve.
- [Pi–Harbor evidence reader](../../alphadiana/harness/pi/harbor_evidence.py)
  decodes saved Pi artifacts for the unchanged result and graph APIs.
- [Bio](../../extensions/bio/README.md) and [robotics](../../extensions/robotics/README.md)
  share the existing Diana import paths when the matching companion wheel is
  installed. Existing YAML presets keep their component keys.
