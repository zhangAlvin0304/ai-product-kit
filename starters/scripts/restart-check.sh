#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
exec "${BACKEND_PYTHON:-backend/.venv/bin/python}" scripts/probe.py "$@"
