#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "$0")"
bash kit.sh "$@"
read -r -p "按回车退出" _
