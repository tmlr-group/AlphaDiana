#!/usr/bin/env bash
# AlphaDiana installation script
#
# Creates a conda environment, installs alphadiana + dependencies.
# Assumes conda is available on PATH.

set -e

ENV_NAME="${ALPHADIANA_ENV:-alphadiana}"
PYTHON_VERSION="${ALPHADIANA_PYTHON:-3.12}"
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
INSTALL_EXTRAS="${ALPHADIANA_EXTRAS-cli,analysis,benchmarks,agents}"
source "$PROJECT_ROOT/install/setup/system_wheels.sh"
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

INSTALL_TARGET="$PROJECT_ROOT"
if [ -n "$INSTALL_EXTRAS" ]; then
    INSTALL_TARGET="${INSTALL_TARGET}[${INSTALL_EXTRAS}]"
fi
COMPANIONS=()
case ",${INSTALL_EXTRAS}," in
    *,bio,*|*,bio-*,*|*,perturbhd-*,*) COMPANIONS+=(-e "$PROJECT_ROOT/extensions/bio") ;;
esac
case ",${INSTALL_EXTRAS}," in
    *,robotics,*) COMPANIONS+=(-e "$PROJECT_ROOT/extensions/robotics") ;;
esac
source_install=(python -m pip install --constraint "$PIP_CONSTRAINT" -e "$INSTALL_TARGET" "${COMPANIONS[@]}")
check_alpha_source_dependencies "${source_install[@]}"
install_alpha_system_wheels "$INSTALL_EXTRAS" python -m pip
"${source_install[@]}"
python -m pip install aiohttp datasets huggingface_hub openai pydantic pyyaml requests httpx ray

echo
echo "Done. Activate with: conda activate ${ENV_NAME}"
