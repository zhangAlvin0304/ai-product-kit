#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "$0")"
exec "${KIT_PYTHON:-python3}" -m forge.cli 复核 "$@"
