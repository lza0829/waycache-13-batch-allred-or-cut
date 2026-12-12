#!/bin/sh
# 时序采样波形门：真实编译并运行 tb_basic_rw，要求 SIM_PASS basic_rw
# 且日志中存在 WAVE 逐拍采样（供时序采样页波形轨绘制）。
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
. "$ROOT/scripts/eda_env.sh"
cd "$ROOT"
sh "$ROOT/scripts/run_basic.sh"
if ! grep -q "^WAVE " "$ROOT/data/runs/basic.log"; then
  echo "WAVE_GATE_FAIL no_wave_samples"
  exit 1
fi
WAVE_CNT=$(grep -c "^WAVE " "$ROOT/data/runs/basic.log" || true)
echo "WAVE_GATE_PASS basic_rw wave_samples=$WAVE_CNT"
