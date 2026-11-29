#!/usr/bin/env bash
# Source this helper to select approved providers for the Diana checkout.

_ALPHADIANA_SYSTEM_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
_ALPHADIANA_SYSTEM_SELECTION=""
ALPHADIANA_SYSTEM_WHEELS=()
_ALPHADIANA_SYSTEM_PACKAGES=()

resolve_alpha_system_wheels() {
    local extras="${1:-}" packages="alphacore" output work
    local fetch_python="${ALPHADIANA_FETCH_PYTHON:-python3}"
    local fetch_args selection
    local bundle="${ALPHADIANA_ARTIFACT_BUNDLE:-}"
    local manifest="${ALPHADIANA_ARTIFACT_MANIFEST:-}"
    local registry="${ALPHADIANA_ARTIFACT_REGISTRY:-}"
    if [ -n "${ALPHADIANA_WHEELHOUSE:-}" ]; then
        echo "Use ALPHADIANA_ARTIFACT_BUNDLE with an approved manifest and wheels directory." >&2
        return 2
    fi
    case ",${extras}," in *,cli,*|*,workspace,*) packages="${packages},alphacore-cli" ;; esac
    case ",${extras}," in *,dashboard,*|*,workspace,*) packages="${packages},alphacore-gui" ;; esac
    case ",${extras}," in *,apollo,*) packages="${packages},alphaapollo" ;; esac
    selection="$packages|$bundle|$manifest|$registry|${ALPHADIANA_ARTIFACT_OUTPUT:-}"
    if [ "$selection" = "$_ALPHADIANA_SYSTEM_SELECTION" ]; then
        return 0
    fi
    if [ -n "${ALPHADIANA_ARTIFACT_OUTPUT:-}" ]; then
        output="$ALPHADIANA_ARTIFACT_OUTPUT"
    else
        work="$(mktemp -d "${TMPDIR:-/tmp}/alphadiana-artifacts.XXXXXX")" || return
        output="${work}/providers"
    fi
    fetch_args=("$fetch_python" "$_ALPHADIANA_SYSTEM_ROOT/scripts/prepare_source_wheels.py"
        --output "$output" --packages "$packages")
    if [ -n "$bundle" ]; then fetch_args+=(--bundle "$bundle"); fi
    if [ -n "$manifest" ]; then fetch_args+=(--manifest "$manifest"); fi
    if [ -n "$registry" ]; then fetch_args+=(--registry "$registry"); fi
    "${fetch_args[@]}" || return
    output="$(cd "$output" && pwd -P)" || return
    # Keep the selected manifest and receipt with the installation.
    ALPHADIANA_SYSTEM_WHEELS=("${output}/wheels/"*.whl)
    if [ ! -f "${ALPHADIANA_SYSTEM_WHEELS[0]}" ]; then
        echo "Artifact fetch returned no selected provider wheels." >&2
        return 2
    fi
    IFS=, read -r -a _ALPHADIANA_SYSTEM_PACKAGES <<< "$packages"
    export ALPHADIANA_SYSTEM_ARTIFACTS="$output"
    export PIP_CONSTRAINT="${output}/constraints.txt"
    _ALPHADIANA_SYSTEM_SELECTION="$selection"
}

check_alpha_source_dependencies() {
    # Resolve provider names through their exact hash-pinned constraints. Passing
    # wheel paths as well gives pip a second direct reference without the hash.
    "$@" --dry-run "${_ALPHADIANA_SYSTEM_PACKAGES[@]}"
}

install_alpha_system_wheels() {
    local extras="${1:-}"
    shift
    resolve_alpha_system_wheels "$extras" || return
    "$@" install --constraint "$PIP_CONSTRAINT" --no-deps --force-reinstall \
        "${_ALPHADIANA_SYSTEM_PACKAGES[@]}"
}
