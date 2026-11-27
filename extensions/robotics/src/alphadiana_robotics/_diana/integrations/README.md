# Apollo-facing extension modules

See [Apollo modules](apollo/README.md) for the extension's provider and compatibility paths.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`apollo/`](apollo/README.md) | Robotics agent and scorers consume Apollo episodes. |

## Domain contract and usage

- The `apollo/` child projects the supported Apollo native episode APIs into Diana evaluation.
- Apollo owns episode execution; Diana owns task binding, provenance, and independent outcome interpretation.

## Verification

Use [the affected capability tests](../../../../../../tests/unit/integrations/README.md).

Parent guide: [Diana namespace additions](../README.md).
