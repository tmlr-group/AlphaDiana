# Native ZeroClaw trace fixture

Captured from ZeroClaw 0.6.9 with Qwen/Qwen3.5-27B on 2026-09-28 UTC. Prompt: use the shell tool to calculate 173 multiplied by 29 with Python, then report the result. Two actual provider calls and one native shell call. This is a constructed diagnostic task executed on the real runtime, not a benchmark acceptance result. Native event bytes are retained without edits; localhost URLs are ephemeral proxy addresses and contain no credentials.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`native-0.6.9-tool-trace.jsonl`](native-0.6.9-tool-trace.jsonl) | Line-delimited native 0.6.9 tool trace records; each line is an independently parsed input. |

## Running and maintaining this scope

- These are test inputs. Keep constructed fixtures distinct from recorded-and-normalized inputs in the owning fixture description.
- Change a fixture with the consumer test that interprets it. Preserve task IDs, schemas, and assertions needed by that test.
- Use English fixture text. Unicode path and stream cases may use non-ASCII English words; they should retain their intended encoding boundary.
- Use [the parent test guide](../README.md) to locate executable consumers and prerequisites.
- The [validation guide](../../../docs/development/validation.md) explains source, installed-artifact, and live-runtime evidence boundaries.

Parent guide: [Shared test records](../README.md).
