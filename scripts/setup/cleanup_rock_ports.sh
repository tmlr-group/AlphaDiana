#!/usr/bin/env bash
# Compatibility entry point; installation owns the implementation.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)/install/setup/cleanup_rock_ports.sh" "$@"
