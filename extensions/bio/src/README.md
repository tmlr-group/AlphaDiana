# Wheel sources

Use [the package source](alphadiana_bio/_diana/README.md) for the files installed in Diana's namespace.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`alphadiana_bio/`](alphadiana_bio/README.md) | Registration loads this companion's entries into the Diana registries. |

## Companion packaging and entry points

- The `alphadiana-bio` distribution is built separately and requires matching Diana 0.2.4.
- Physical code stays in the companion namespace; registered payloads support the established `alphadiana.*` import paths.
- Follow [the companion guide](../README.md) and the [installation availability guide](../../../docs/getting-started/installation.md) before selecting a live profile.
- Preserve LICENSE/NOTICE files, generated schemas/catalogs, and source provenance when changing packaging or resources.

## Verification

Start with [Bio preparation and scoring tests](../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [AlphaDiana Bio extension](../README.md).
