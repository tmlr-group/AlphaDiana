# Bio fixture subject

The [Bio Pi fixture](bio_pi_fixture.py) supplies constructed local responses to the integration tests.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio_pi_fixture.py`](bio_pi_fixture.py) | Explicit synthetic Bio/Pi flow fixture, without STATE weights or TEST labels. |

## Domain contract and usage

- Fixtures are constructed Bio/Pi subjects for integration checks.
- They contain neither STATE weights nor protected TEST labels and do not establish model quality.
- Use [the companion guide](../../../../README.md) for installation and domain prerequisites.

## Verification

Start with [Bio preparation and scoring tests](../../../../../../tests/unit/data_preprocess/bio/README.md) and select the affected scoring, harness, or integration tests from [the test map](../../../../../../tests/README.md).
Live model, simulator, and GPU checks require their documented runtime inputs.

Parent guide: [Diana namespace additions](../README.md).
