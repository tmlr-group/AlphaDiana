#!/usr/bin/env bash
# Source this helper to prepare verified providers for an explicit Diana candidate.

_ALPHADIANA_SYSTEM_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
_ALPHADIANA_SYSTEM_SELECTION=""
ALPHADIANA_SYSTEM_WHEELS=()
_ALPHADIANA_SYSTEM_PACKAGES=()

resolve_alpha_system_wheels() {
    local extras="${1:-}" packages="alphacore" output work
    local fetch_python="${ALPHADIANA_FETCH_PYTHON:-python3}"
    local fetch_args
    if [ -n "${ALPHADIANA_WHEELHOUSE:-}" ]; then
        echo "ALPHADIANA_WHEELHOUSE does not establish artifact identity. Use ALPHADIANA_ARTIFACT_BUNDLE for a verified offline bundle." >&2
        return 2
    fi
    case ",${extras}," in *,cli,*) packages="${packages},alphacore-cli" ;; esac
    case ",${extras}," in *,dashboard,*) packages="${packages},alphacore-gui" ;; esac
    case ",${extras}," in *,apollo,*) packages="${packages},alphaapollo" ;; esac
    if [ "$packages" = "$_ALPHADIANA_SYSTEM_SELECTION" ]; then
        return 0
    fi
    if [ -n "${ALPHADIANA_ARTIFACT_OUTPUT:-}" ]; then
        output="$ALPHADIANA_ARTIFACT_OUTPUT"
    else
        work="$(mktemp -d "${TMPDIR:-/tmp}/alphadiana-artifacts.XXXXXX")" || return
        output="${work}/providers"
    fi
    fetch_args=("$fetch_python" "$_ALPHADIANA_SYSTEM_ROOT/scripts/fetch_artifacts.py"
        --manifest "$_ALPHADIANA_SYSTEM_ROOT/artifacts/combination.json"
        --registry "$_ALPHADIANA_SYSTEM_ROOT/artifacts/registry.json"
        --output "$output" --packages "$packages" --candidate alphadiana)
    if [ -n "${ALPHADIANA_ARTIFACT_BUNDLE:-}" ]; then
        fetch_args+=(--bundle "$ALPHADIANA_ARTIFACT_BUNDLE")
    fi
    "${fetch_args[@]}" || return
    output="$(cd "$output" && pwd -P)" || return
    # These files came from the verified selected bundle; filenames alone are
    # never an approval mechanism. Keep the output and receipt for reproduction.
    ALPHADIANA_SYSTEM_WHEELS=("${output}/wheels/"*.whl)
    if [ ! -f "${ALPHADIANA_SYSTEM_WHEELS[0]}" ]; then
        echo "Artifact fetch returned no selected provider wheels." >&2
        return 2
    fi
    IFS=, read -r -a _ALPHADIANA_SYSTEM_PACKAGES <<< "$packages"
    export ALPHADIANA_SYSTEM_ARTIFACTS="$output"
    export PIP_CONSTRAINT="${output}/constraints.txt"
    _ALPHADIANA_SYSTEM_SELECTION="$packages"
}

install_alpha_system_wheels() {
    local extras="${1:-}"
    shift
    resolve_alpha_system_wheels "$extras" || return
    # Reinstall exact provider bytes; later dependency resolution retains these
    # constraints and blocks every unselected first-party distribution.
    "$@" install --constraint "$PIP_CONSTRAINT" --no-deps --force-reinstall \
        "${_ALPHADIANA_SYSTEM_PACKAGES[@]}"
}
