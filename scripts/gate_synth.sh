#!/bin/sh
# 综合净查无锁存门：yosys 层级综合全部核心 RTL，要求 SYNTH_PASS
# 且综合报告解析零隐含锁存器、零组合环路。
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
. "$ROOT/scripts/eda_env.sh"
cd "$ROOT"
sh "$ROOT/scripts/run_synth.sh"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
python3 - "$ROOT/data/runs/synth.log" <<'PY'
import sys
from harness import synth_report
info = synth_report.parse_synth_log(open(sys.argv[1], encoding="utf-8", errors="replace").read())
if not info["passed"] or info["latch_hits"] != 0 or info["loop_hits"] != 0:
    print(f"SYNTH_GATE_FAIL latch={info['latch_hits']} loop={info['loop_hits']}")
    sys.exit(1)
print(f"SYNTH_GATE_PASS zero_latch latch_hits={info['latch_hits']} loop_hits={info['loop_hits']} cells={info['total_cells']}")
PY
