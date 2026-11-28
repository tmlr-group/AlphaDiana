# Bio fixture subject

The [Bio Pi fixture](bio_pi_fixture.py) supplies constructed local responses to the integration tests.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bio_pi_fixture.py`](bio_pi_fixture.py) | Explicit synthetic Bio/Pi flow fixture, without STATE weights or TEST labels. |

## Domain contract and usage

- Fixtures are constructed Bio/Pi subjects for integration checks.
- They contain neither STATE weights nor protected TEST labels and do not establish model quality.

## Verification

Use [the affected capability tests](../../../../../../tests/integration/test_bio_pi_evaluation.py) and [the Apollo route test](../../../../../../tests/integration/test_bio_apollo_evaluation.py).

Parent guide: [Diana namespace additions](../README.md).
