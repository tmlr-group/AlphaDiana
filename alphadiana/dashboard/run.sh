#!/usr/bin/env bash
# Legacy launcher: environment resolution stays compatible; Core owns presentation.
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
export ALPHADIANA_PROJECT_ROOT="$PROJECT_ROOT"
LOCAL_ENV_FILE="$PROJECT_ROOT/scripts/.alphadiana_env"
if [ -f "$LOCAL_ENV_FILE" ]; then
    source "$LOCAL_ENV_FILE"
fi

resolve_python() {
    # 1. Explicit override
    if [ -n "$ALPHADIANA_PYTHON" ] && [ -x "$ALPHADIANA_PYTHON" ]; then
        echo "$ALPHADIANA_PYTHON"
        return 0
    fi

    # 2. If current python already imports AlphaDiana, keep it.
    if python3 -c "import alphadiana" &>/dev/null; then
        echo "python3"
        return 0
    fi

    # 3. Try to find the checkout-local conda env written by setup/quickstart.
    local conda_envs_output
    if command -v conda &>/dev/null; then
        conda_envs_output="$(conda info --envs 2>/dev/null || true)"
        local env_path
        env_path="$(echo "$conda_envs_output" | awk -v env_name="${ALPHADIANA_ENV_NAME:-}" '$1 == env_name {print $NF}')"
        if [ -n "$env_path" ] && [ -x "$env_path/bin/python" ]; then
            echo "$env_path/bin/python"
            return 0
        fi
    fi

    # 4. Fallback to current python3
    echo "python3"
    return 0
}

PYTHON="$(resolve_python)"
export ALPHADIANA_PYTHON="$PYTHON"
LAUNCHER="$("$PYTHON" -c 'from pathlib import Path; import alphacore_gui.evaluation; print(Path(alphacore_gui.evaluation.__file__).with_name("run.sh"))')"
exec bash "$LAUNCHER" "$@"
