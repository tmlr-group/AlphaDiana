#!/usr/bin/env bash
# Explicit execution entry point; prepare/status alone never contact a model.
set -euo pipefail
umask 077
audit_code_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ $# -ne 1 ]]; then
  echo "Usage: bash run_audit.sh /absolute/path/to/your/new-or-existing-run" >&2
  exit 1
fi
audit_run_dir="$1"
if [[ "$audit_run_dir" != /* ]]; then
  echo "Use an absolute run path in a directory you own." >&2
  exit 1
fi
if [[ ! -f "$audit_run_dir/manifest.json" ]]; then
  python3 "$audit_code_dir/audit.py" prepare \
    --db /data2/xuan/action_audit_handoff/annotation.db --run "$audit_run_dir"
fi
python3 "$audit_code_dir/audit.py" run --run "$audit_run_dir" \
  --model gpt-5.6-sol --effort high --workers 4 --codex "${CODEX_BIN:-codex}"
python3 "$audit_code_dir/audit.py" status --run "$audit_run_dir"
python3 "$audit_code_dir/agreement.py" --run "$audit_run_dir" \
  --output "$audit_run_dir/analysis" --reuse-existing
