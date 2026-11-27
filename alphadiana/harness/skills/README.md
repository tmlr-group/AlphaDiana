# Skills

Skill bundles consumed by `agent.config.skill_folder` in benchmark configs. Each bundle is a directory containing a top-level `SKILL.md` describing what the skill does, plus optional sub-files (references, sub-skill folders, etc.).

## Bundles in this directory

### `advanced-maths/` (~384 KB)
Forces disciplined symbolic + numeric reasoning. 7-step protocol covering restate, tool-pick, step-out, unit audit, magnitude sanity-check, second-route verification, commit. Adapted from `rand/cc-polymath/skills/math`.

### `anthropic-bundle/` (~15 MB)
Anthropic's official Skills SDK content (Apache 2.0 for most, source-available for `docx/pdf/pptx/xlsx`). 18 sub-skills including `pdf`, `xlsx`, `pptx`, `canvas-design`, `webapp-testing`, `mcp-builder`, `skill-creator`, etc. The bundle's top-level `SKILL.md` is an index pointing to each sub-skill. Source: https://github.com/anthropics/skills

See `anthropic-bundle/THIRD_PARTY_NOTICES.md` for license details on third-party assets (ImageIO, FFmpeg, OOXML schemas, fonts).

## Usage from a config yaml

```yaml
agent:
  config:
    # Bare name — resolves to alphadiana/harness/skills/<name>/
    skill_folder: "advanced-maths"
```

Other accepted forms:
- Relative path: `skill_folder: "alphadiana/harness/skills/advanced-maths"` (resolved against cwd)
- Absolute path: `skill_folder: "/abs/path/to/your_skill_dir"`

The harness then makes the bundle reachable to the model:
- [**OpenCode**](../opencode/agent.py) copies the skill assets to the controller workspace at `<workdir>/skills/<name>/`. The model reads `./skills/<name>/SKILL.md`.
- [**ZeroClaw**](../zeroclaw/agent.py) uploads the skill assets to the ROCK workspace at `<workspace_dir>/skills/<name>/`. The model reads `~/.zeroclaw/workspace/skills/<name>/SKILL.md`.

The system prompt must instruct the model to consult the skill — neither harness auto-injects skill content into context (cf. Claude Code, which auto-injects skill frontmatter metadata at session start).

## Directory guides

READMEs marked as Diana repository directory guides support source navigation.
Direct OpenCode and ZeroClaw runs and newly planned campaigns exclude these
guides from Diana's bundled skill inputs. A resumed campaign uses the files
captured in its saved plan, which can include guides from an earlier version.
The skill entry points and upstream reference READMEs remain available to the
subject. Custom skill folders keep their own files.

Start new directory-only guides in this tree with
`<!-- Diana repository directory guide -->` on the first line.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`advanced-maths/`](advanced-maths/README.md) | The skill entry points agents to mathematical reference notes. |
| [`anthropic-bundle/`](anthropic-bundle/README.md) | Vendored Anthropic skill entry points, scripts, references, templates, and component notices. |

## Selection and staging ownership

- These are static skill resources. `harness/base.py` resolves `skill_folder` and copies the selected bundle; each adapter owns its runtime invocation.
- OpenCode, ZeroClaw, and campaign asset freezing reuse the existing staging contract. Marked Diana guides are excluded; upstream reference READMEs remain inputs.
- Add a skill through its SKILL.md and declared resources. Check the runtime-skill asset tests before changing bundle layout or selection.

Parent guide: [Harness ownership](../README.md).
