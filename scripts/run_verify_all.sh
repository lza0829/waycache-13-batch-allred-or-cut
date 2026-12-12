#!/bin/sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
sh "$ROOT/scripts/run_batch_traces.sh"
sh "$ROOT/scripts/run_synth.sh"
sh "$ROOT/scripts/check_profiles.sh"
# 成批轨检裁决矩阵：按当前持久化规则复现 7 套样本并对照 oracle 自检
# （两套独立脚本与规则对调/邻核/硬件门的完整验收见 scripts/run_batch_acceptance.sh）
sh "$ROOT/scripts/run_batch_ruling.sh"
echo "VERIFY_ALL_PASS"
