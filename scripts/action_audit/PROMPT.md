# Six-class action annotation prompt

The single authoritative human-protocol v2 prompt is
[action_prompt.md](../../alphadiana/analysis/actions/action_prompt.md).
The audit runner and Python API both load that packaged resource through
`alphadiana.analysis.actions.protocol`. This file is a navigation link, not a
second prompt. Existing frozen audit runs retain their original instructions.
