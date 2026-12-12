#!/bin/sh
# 切换成批轨检裁定规则并持久化（冷启动复查仍遵循同一规则）：
#   scripts/switch_batch_rule.sh batch_allred|batch_cut
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
python3 -m harness.batch_cli set-rule "$1"
echo "--- 冷启动新进程复查（show-rule 为全新进程读盘）---"
python3 -m harness.batch_cli show-rule
