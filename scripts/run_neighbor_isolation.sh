#!/bin/sh
# 邻核隔离 + 双核隔墙旁路双线程并发取样验收入口。
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
. "$ROOT/scripts/eda_env.sh"
cd "$ROOT"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
python3 "$ROOT/scripts/check_neighbor_isolation.py"
