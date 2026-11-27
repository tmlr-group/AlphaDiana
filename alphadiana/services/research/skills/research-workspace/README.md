# Research workspace product skill

The skill defines how the assistant locates workspace evidence, calls
supported operations and presents research artifacts.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`SKILL.md`](SKILL.md) | Skill entry point, required procedure, and completion criteria. |

## Product help ownership

- The assistant loads this directory's `SKILL.md` through `ResearchService.usage_guidance()`; the instruction file owns product behavior.
- These READMEs describe source navigation. Keep service operations, capabilities, and returned schemas authoritative.
- Verify the actual skill loader when changing instruction resources; source presence alone does not establish installed availability.

Parent guide: [Research workspace help](../README.md).
