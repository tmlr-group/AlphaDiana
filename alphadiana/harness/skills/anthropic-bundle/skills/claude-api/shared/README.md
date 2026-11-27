<!-- Diana repository directory guide -->

# Shared Claude API references

These notes explain agent design, supported services, error codes and common
Managed Agents concepts. This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`agent-design.md`](agent-design.md) | This file covers decision heuristics for building agents on the Claude API: which primitives to reach for, how to design your tool surface, and how to manage context and cost over long runs. |
| [`error-codes.md`](error-codes.md) | This file documents HTTP error codes returned by the Claude API, their common causes, and how to handle them. |
| [`live-sources.md`](live-sources.md) | This file contains WebFetch URLs for fetching current information from platform.claude.com and Agent SDK repositories. |
| [`managed-agents-api-reference.md`](managed-agents-api-reference.md) | All endpoints require `x-api-key` and `anthropic-version: 2023-06-01` headers. |
| [`managed-agents-client-patterns.md`](managed-agents-client-patterns.md) | Patterns you'll write on the client side when driving a Managed Agent session, grounded in working SDK examples. |
| [`managed-agents-core.md`](managed-agents-core.md) | Managed Agents is built around four core concepts: |
| [`managed-agents-environments.md`](managed-agents-environments.md) | Creating a session requires an `environment_id`. |
| [`managed-agents-events.md`](managed-agents-events.md) | Send events to a session via `POST /v1/sessions/{id}/events`. |
| [`managed-agents-memory.md`](managed-agents-memory.md) | Sessions are ephemeral by default — when one ends, anything the agent learned is gone. |
| [`managed-agents-onboarding.md`](managed-agents-onboarding.md) | Use this when a user wants to set up a Managed Agent from scratch. |
| [`managed-agents-overview.md`](managed-agents-overview.md) | Managed Agents provisions a container per session as the agent's workspace. |
| [`managed-agents-tools.md`](managed-agents-tools.md) | **Recommendation:** Enable all prebuilt tools via `agent_toolset_20260401`, then disable individually as needed. |
| [`model-migration.md`](model-migration.md) | How to move existing code to newer Claude models. |
| [`models.md`](models.md) | **Only use exact model IDs listed in this file.** Never guess or construct model IDs — incorrect IDs will cause API errors. |
| [`prompt-caching.md`](prompt-caching.md) | This file covers how to design prompt-building code for effective caching. |
| [`tool-use-concepts.md`](tool-use-concepts.md) | This file covers the conceptual foundations of tool use with the Claude API. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Claude API skill](../README.md).
