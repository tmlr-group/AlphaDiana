# Research workspace help

These instructions are loaded by the research workspace's product assistant.
The child skill documents the workflow and its supported operations.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`research-workspace/`](research-workspace/README.md) | The skill defines how the assistant locates workspace evidence, calls supported operations and presents research artifacts. |

## Product help ownership

- The assistant loads `research-workspace/SKILL.md` through `ResearchService.usage_guidance()`; that instruction file owns product behavior.
- These READMEs describe source navigation. Keep service operations, capabilities, and returned schemas authoritative.
- Verify the actual skill loader when changing instruction resources; source presence alone does not establish installed availability.

Parent guide: [Research workspace operations](../README.md).
