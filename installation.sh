#!/usr/bin/env bash
# AlphaDiana installation script
#
# Creates a conda environment, installs alphadiana + dependencies.
# Assumes conda is available on PATH.

set -e

ENV_NAME="${ALPHADIANA_ENV:-alphadiana}"
PYTHON_VERSION="${ALPHADIANA_PYTHON:-3.12}"
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
INSTALL_EXTRAS="${ALPHADIANA_EXTRAS-cli,analysis,benchmarks,agents}"
source "$PROJECT_ROOT/scripts/setup/system_wheels.sh"
resolve_alpha_system_wheels "$INSTALL_EXTRAS"

if ! command -v conda >/dev/null 2>&1; then
    echo "Error: conda not found on PATH" >&2
    exit 1
fi

if ! conda env list | grep -q "^${ENV_NAME} "; then
    echo "Creating conda env: ${ENV_NAME} (python ${PYTHON_VERSION})"
    conda create -n "${ENV_NAME}" python="${PYTHON_VERSION}" -y
fi

source "$(conda info --base)/etc/profile.d/conda.sh"
conda activate "${ENV_NAME}"

install_alpha_system_wheels "$INSTALL_EXTRAS" python -m pip
INSTALL_TARGET="$PROJECT_ROOT"
if [ -n "$INSTALL_EXTRAS" ]; then
    INSTALL_TARGET="${INSTALL_TARGET}[${INSTALL_EXTRAS}]"
fi
python -m pip install --find-links "$ALPHADIANA_WHEELHOUSE" -e "$INSTALL_TARGET"
python -m pip install aiohttp datasets huggingface_hub openai pydantic pyyaml requests httpx ray

echo
echo "Done. Activate with: conda activate ${ENV_NAME}"
