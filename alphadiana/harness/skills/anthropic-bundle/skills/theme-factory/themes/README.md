<!-- Diana repository directory guide -->

# Theme definitions

Each theme reference provides the colors and fonts to apply to an artifact.
This is part of the vendored Anthropic skill bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`arctic-frost.md`](arctic-frost.md) | A cool and crisp winter-inspired theme that conveys clarity, precision, and professionalism. |
| [`botanical-garden.md`](botanical-garden.md) | A fresh and organic theme featuring vibrant garden-inspired colors for lively presentations. |
| [`desert-rose.md`](desert-rose.md) | A soft and sophisticated theme with dusty, muted tones perfect for elegant presentations. |
| [`forest-canopy.md`](forest-canopy.md) | A natural and grounded theme featuring earth tones inspired by dense forest environments. |
| [`golden-hour.md`](golden-hour.md) | A rich and warm autumnal palette that creates an inviting and sophisticated atmosphere. |
| [`midnight-galaxy.md`](midnight-galaxy.md) | A dramatic and cosmic theme with deep purples and mystical tones for impactful presentations. |
| [`modern-minimalist.md`](modern-minimalist.md) | A clean and contemporary theme with a sophisticated grayscale palette for maximum versatility. |
| [`ocean-depths.md`](ocean-depths.md) | A professional and calming maritime theme that evokes the serenity of deep ocean waters. |
| [`sunset-boulevard.md`](sunset-boulevard.md) | A warm and vibrant theme inspired by golden hour sunsets, perfect for energetic and creative presentations. |
| [`tech-innovation.md`](tech-innovation.md) | A bold and modern theme with high-contrast colors perfect for cutting-edge technology presentations. |

## Resource use and maintenance

- The parent skill selects these reference, script, template, or schema resources. Open its SKILL.md to identify the supported workflow.
- Use the entries above to locate the resource that implements the required operation. Keep relative paths stable when updating callers.
- Retain upstream provenance and component licenses from [the bundle notices](../../../THIRD_PARTY_NOTICES.md). Documentation edits do not relicense bundled assets.
- The first-line Diana directory-guide marker keeps this README out of newly staged bundled model inputs. Keep that marker intact.

Parent guide: [Artifact theme skill](../README.md).
