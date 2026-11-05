#!/usr/bin/env bash
# Supported historical development-install entry point.
exec bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)/install/develop.sh" "$@"
