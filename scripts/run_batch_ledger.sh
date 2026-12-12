#!/bin/sh
# 轨检脚本二（独立台账复核）入口：
#   scripts/run_batch_ledger.sh [batch_allred|batch_cut]
# 该脚本直接运行纯标准库的 scripts/batch_ledger_audit.py，与脚本一互不导入。
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
. "$ROOT/scripts/eda_env.sh"
cd "$ROOT"
RULE="${1:-}"
if [ -n "$RULE" ]; then
  python3 "$ROOT/scripts/batch_ledger_audit.py" "$RULE"
else
  python3 "$ROOT/scripts/batch_ledger_audit.py"
fi
