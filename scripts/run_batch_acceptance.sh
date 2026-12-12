#!/bin/sh
# 成批轨检任务总验收（两项独立交付条件一次跑完）：
#   1) 时序采样波形门 + 综合净查无锁存门双双亮绿；
#   2) 7 套样本（6 套合装排位组合 + 1 套纯单份对照，≥4）在
#      batch_allred / batch_cut 两规则下由两套独立轨检脚本一致复现，
#      规则对调整表对调、冷启动持久化、邻核隔离与双线程并发取样成立。
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
. "$ROOT/scripts/eda_env.sh"
cd "$ROOT"

echo "########## 门一：时序采样波形门 ##########"
sh "$ROOT/scripts/gate_waveform.sh"

echo "########## 门二：综合净查无锁存门 ##########"
sh "$ROOT/scripts/gate_synth.sh"

echo "########## 批量裁决矩阵 / 双脚本交叉 / 对调 / 冷启动 / 邻核 ##########"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
python3 -m harness.batch_acceptance
