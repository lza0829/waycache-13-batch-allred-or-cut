#!/bin/sh
# 轨检脚本一（canonical 裁定引擎）入口：
#   scripts/run_batch_ruling.sh [batch_allred|batch_cut]
# 不带参数时读取持久化的当前裁定规则（冷启动新进程同样读盘）。
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
. "$ROOT/scripts/eda_env.sh"
cd "$ROOT"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
RULE="${1:-}"
if [ -n "$RULE" ]; then
  python3 -m harness.batch_cli matrix --rule "$RULE"
else
  python3 -m harness.batch_cli matrix
fi
