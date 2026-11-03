#!/usr/bin/env bash
# Source-only helper for installing an explicitly selected system combination.

resolve_alpha_system_wheels() {
    local extras="${1:-}" distribution
    local distributions=(alphacore) matches
    if [ -z "${ALPHADIANA_WHEELHOUSE:-}" ] || [ ! -d "$ALPHADIANA_WHEELHOUSE" ]; then
        echo "Set ALPHADIANA_WHEELHOUSE to the approved system wheelhouse directory." >&2
        return 2
    fi
    ALPHADIANA_WHEELHOUSE="$(cd "$ALPHADIANA_WHEELHOUSE" && pwd -P)" || return
    case ",${extras}," in *,cli,*) distributions+=(alphacore_cli) ;; esac
    case ",${extras}," in *,dashboard,*) distributions+=(alphacore_gui) ;; esac
    ALPHADIANA_SYSTEM_WHEELS=()
    for distribution in "${distributions[@]}"; do
        matches=("${ALPHADIANA_WHEELHOUSE}/${distribution}-"*.whl)
        if [ "${#matches[@]}" -ne 1 ] || [ ! -f "${matches[0]}" ]; then
            echo "Expected exactly one approved ${distribution} wheel in ALPHADIANA_WHEELHOUSE." >&2
            return 2
        fi
        ALPHADIANA_SYSTEM_WHEELS+=("${matches[0]}")
    done
}

install_alpha_system_wheels() {
    local extras="${1:-}"
    shift
    resolve_alpha_system_wheels "$extras" || return
    # Exact paths replace stale same-version development wheels. Public optional
    # dependencies are resolved by the subsequent Diana installation command.
    "$@" install --no-deps --force-reinstall "${ALPHADIANA_SYSTEM_WHEELS[@]}"
}
