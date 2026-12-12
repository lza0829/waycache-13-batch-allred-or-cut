"""成批轨检任务总验收驱动。

一次性核验任务的两项独立交付条件：

1. 名集合裁决：对不少于四套合装样本（本工程固化 7 套，含纯单份对照与
   坏份头/中/尾排位）分别在 ``batch_allred`` / ``batch_cut`` 下，
   用两套相互独立的轨检脚本（A=harness.batch_cli，B=scripts/batch_ledger_audit.py）
   复现并逐份交叉比对；随后执行规则对调 + 全新进程冷启动复查；
   再运行邻核隔离与双线程并发取样验收。
2. 硬件门：读取时序采样波形门（basic.log 的 SIM_PASS + WAVE 采样）与
   综合净查无锁存门（synth.log 的 SYNTH_PASS + synth_report 零锁存/零环路）。

产出 ``data/runs/batch_acceptance_report.json``，全部通过打印
``BATCH_ACCEPTANCE_PASS`` 并以 0 退出。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from harness import batch_oracle, batch_rules, synth_report  # noqa: E402

RUNS = ROOT / "data" / "runs"


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = f"{ROOT}{os.pathsep}{env.get('PYTHONPATH', '')}"
    return env


def run_shell(script: str, *args: str, log_name: str, timeout: int = 420) -> dict[str, Any]:
    log_path = RUNS / log_name
    RUNS.mkdir(parents=True, exist_ok=True)
    cmd = ["sh", str(ROOT / "scripts" / script), *args]
    with log_path.open("w", encoding="utf-8") as fh:
        proc = subprocess.run(cmd, cwd=str(ROOT), env=_env(), stdout=fh,
                               stderr=subprocess.STDOUT, text=True, timeout=timeout)
    text = log_path.read_text(encoding="utf-8", errors="replace")
    return {
        "script": script, "args": list(args), "rc": proc.returncode,
        "log": str(log_path.relative_to(ROOT)),
        "marker_a_pass": "BATCH_TRACK_SCRIPT_A_PASS" in text,
        "marker_b_pass": "BATCH_TRACK_SCRIPT_B_PASS" in text,
        "tail": "\n".join(text.splitlines()[-6:]),
    }


def load_json(rel: str) -> dict[str, Any]:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def cross_compare(rule: str) -> dict[str, Any]:
    """交叉比对脚本 A / B 在同一规则下的矩阵台账。"""
    rep_a = load_json("data/runs/batch_matrix_a.json")
    rep_b = load_json("data/runs/batch_matrix_b.json")
    a_by = {e["assembly_id"]: e for e in rep_a["entries"]}
    b_by = {e["assembly_id"]: e for e in rep_b["entries"]}
    mismatches: list[str] = []
    compared = 0
    for aid in batch_oracle.EXPECTED_QUALIFIED_CODES:
        if aid not in a_by or aid not in b_by:
            mismatches.append(f"{aid}: 缺少 A/B 台账")
            continue
        a, b = a_by[aid], b_by[aid]
        compared += 1
        for key in ("qualified_codes", "qualified_names", "golden_roster_names", "bad_codes"):
            if a.get(key) != b.get(key):
                mismatches.append(f"{aid}[{rule}] {key}: A={a.get(key)} B={b.get(key)}")
        if not (a.get("consistency_ok") and b.get("consistency_ok")):
            mismatches.append(f"{aid}[{rule}] 一致性标志非真")
        expected = batch_oracle.EXPECTED_QUALIFIED_CODES[aid][rule]
        if a.get("qualified_codes") != expected:
            mismatches.append(f"{aid}[{rule}] A 不符合权威预期 {expected}")
    return {"rule": rule, "compared_samples": compared, "mismatches": mismatches,
            "a_sample_count": rep_a.get("sample_count"), "b_sample_count": rep_b.get("sample_count")}


def check_hardware_gates() -> dict[str, Any]:
    basic_log = (RUNS / "basic.log").read_text(encoding="utf-8", errors="replace") if (RUNS / "basic.log").exists() else ""
    wave_count = sum(1 for ln in basic_log.splitlines() if ln.startswith("WAVE "))
    wave_gate = ("SIM_PASS basic_rw" in basic_log) and wave_count >= 40
    synth_log = (RUNS / "synth.log").read_text(encoding="utf-8", errors="replace") if (RUNS / "synth.log").exists() else ""
    info = synth_report.parse_synth_log(synth_log) if synth_log else {
        "passed": False, "latch_hits": 999, "loop_hits": 999, "total_cells": 0}
    synth_gate = ("SYNTH_PASS" in synth_log) and info["passed"] and info["latch_hits"] == 0 and info["loop_hits"] == 0
    return {
        "waveform_gate_green": wave_gate,
        "basic_sim_pass": "SIM_PASS basic_rw" in basic_log,
        "wave_samples": wave_count,
        "synth_gate_green": synth_gate,
        "synth_pass_marker": "SYNTH_PASS" in synth_log,
        "latch_hits": info["latch_hits"],
        "loop_hits": info["loop_hits"],
        "total_cells": info.get("total_cells", 0),
    }


def cold_start_rule_check(rule: str) -> dict[str, Any]:
    """全新 python 进程读取持久化规则（冷启动复查）。"""
    proc = subprocess.run(
        [sys.executable, "-m", "harness.batch_cli", "show-rule"],
        cwd=str(ROOT), env=_env(), capture_output=True, text=True, timeout=60,
    )
    out = proc.stdout + proc.stderr
    return {"rule": rule, "rc": proc.returncode,
            "shows_rule": f"ACTIVE_RULE {rule}" in out, "output": out.strip().splitlines()[:3]}


def main() -> int:
    started = time.strftime("%Y-%m-%dT%H:%M:%S")
    report: dict[str, Any] = {"schema": "waycache.batch_acceptance/v1", "started_at": started}
    failures: list[str] = []

    initial_rule, initial_source = batch_rules.resolve_rule()
    report["initial_rule"] = initial_rule
    report["initial_rule_source"] = initial_source

    # ---- 阶段一：两套脚本 × 两条规则全样本复现 + A/B 交叉比对 ---------------
    stage_runs: dict[str, Any] = {}
    cross: list[dict[str, Any]] = []
    for rule in (batch_rules.RULE_ALLRED, batch_rules.RULE_CUT):
        stage_runs[f"A_{rule}"] = run_shell(
            "run_batch_ruling.sh", rule, log_name=f"accept_a_{rule}.log")
        stage_runs[f"B_{rule}"] = run_shell(
            "run_batch_ledger.sh", rule, log_name=f"accept_b_{rule}.log")
        if stage_runs[f"A_{rule}"]["rc"] != 0 or not stage_runs[f"A_{rule}"]["marker_a_pass"]:
            failures.append(f"脚本一在 {rule} 下未跑通：{stage_runs[f'A_{rule}']['tail']}")
        if stage_runs[f"B_{rule}"]["rc"] != 0 or not stage_runs[f"B_{rule}"]["marker_b_pass"]:
            failures.append(f"脚本二在 {rule} 下未跑通：{stage_runs[f'B_{rule}']['tail']}")
        cmp_res = cross_compare(rule)
        cross.append(cmp_res)
        if cmp_res["mismatches"]:
            failures.extend(cmp_res["mismatches"])

    # 样本数量硬指标：合装组合 ≥4（实际 6 套合装 + 1 套单份对照 = 7）。
    total_sets = len(batch_oracle.EXPECTED_QUALIFIED_CODES)
    combined = len(batch_oracle.REQUIRED_COMBINED_SAMPLES)
    report["sample_counts"] = {"total_sets": total_sets, "combined": combined,
                                "single_control": 1, "min_required": batch_oracle.MIN_TOTAL_SETS}
    if total_sets < batch_oracle.MIN_TOTAL_SETS or combined < 4:
        failures.append(f"样本套数不足：total={total_sets} combined={combined}")

    # ---- 阶段二：同一 2 合法掺 1 非法样本，规则对调整表对调 ----------------
    mid_allred = load_json("data/runs/batch_ledgers/mix_2ok_1bad_mid__batch_allred.json")
    mid_cut = load_json("data/runs/batch_ledgers/mix_2ok_1bad_mid__batch_cut.json")
    flip = {
        "sample": "mix_2ok_1bad_mid",
        "allred_names": mid_allred["qualified_names"],
        "cut_names": mid_cut["qualified_names"],
        "allred_codes": mid_allred["qualified_codes"],
        "cut_codes": mid_cut["qualified_codes"],
        "opposite_ledgers": (
            mid_allred["qualified_codes"] == []
            and mid_cut["qualified_codes"] == ["job_alpha", "job_beta"]
            and mid_allred["golden_roster_names"] == []
            and mid_cut["golden_roster_names"] == mid_cut["qualified_names"]
        ),
    }
    report["rule_flip"] = flip
    if not flip["opposite_ledgers"]:
        failures.append("同一两合法掺一非法样本在两规则下未交出截然相反台账")

    # 排位无关性：2ok1bad 头/中/尾在 cut 下必须同为 [alpha,beta]；allred 全空。
    position_check = {}
    for aid in ("mix_2ok_1bad_head", "mix_2ok_1bad_mid", "mix_2ok_1bad_tail"):
        la = load_json(f"data/runs/batch_ledgers/{aid}__batch_allred.json")
        lc = load_json(f"data/runs/batch_ledgers/{aid}__batch_cut.json")
        position_check[aid] = {
            "allred": la["qualified_codes"], "cut": lc["qualified_codes"],
            "ok": la["qualified_codes"] == [] and lc["qualified_codes"] == ["job_alpha", "job_beta"],
        }
    for aid in ("mix_1ok_2bad_legal_tail", "mix_1ok_2bad_legal_mid", "mix_1ok_2bad_legal_head"):
        la = load_json(f"data/runs/batch_ledgers/{aid}__batch_allred.json")
        lc = load_json(f"data/runs/batch_ledgers/{aid}__batch_cut.json")
        position_check[aid] = {
            "allred": la["qualified_codes"], "cut": lc["qualified_codes"],
            "ok": la["qualified_codes"] == [] and lc["qualified_codes"] == ["job_gamma"],
        }
    report["position_invariance"] = position_check
    if not all(v["ok"] for v in position_check.values()):
        failures.append("坏份排位组合未满足：allred 全空 / cut 仅留真正合格名")

    # ---- 阶段三：切换规则到对面 + 冷启动新进程复查 --------------------------
    opposite = batch_rules.RULE_CUT if initial_rule == batch_rules.RULE_ALLRED else batch_rules.RULE_ALLRED
    switch = run_shell("switch_batch_rule.sh", opposite, log_name="accept_switch.log")
    cold = cold_start_rule_check(opposite)
    # 冷启动后不带参数跑脚本一矩阵：必须按持久化的对面规则复现并通过。
    cold_matrix = run_shell("run_batch_ruling.sh", log_name="accept_cold_matrix.log")
    cold_report = load_json("data/runs/batch_matrix_a.json")
    cold_persist_ok = (
        switch["rc"] == 0 and cold["shows_rule"]
        and cold_matrix["rc"] == 0 and cold_matrix["marker_a_pass"]
        and cold_report["rule"] == opposite
    )
    report["cold_start_switch"] = {"opposite": opposite, "switch_rc": switch["rc"],
                                    "cold_check": cold, "cold_matrix_rule": cold_report["rule"],
                                    "cold_matrix_rc": cold_matrix["rc"],
                                    "ok": cold_persist_ok}
    if not cold_persist_ok:
        failures.append("切换对面规则后冷启动复查未保持同一裁定规则")

    # 切回初始规则，恢复工作区默认状态，并再次冷启动确认。
    restore = run_shell("switch_batch_rule.sh", initial_rule, log_name="accept_restore.log")
    cold_restore = cold_start_rule_check(initial_rule)
    report["restore_initial"] = {"rule": initial_rule, "rc": restore["rc"],
                                 "cold_shows": cold_restore["shows_rule"]}
    if restore["rc"] != 0 or not cold_restore["shows_rule"]:
        failures.append(f"未能恢复初始规则 {initial_rule}")

    # ---- 阶段四：邻核隔离 + 双线程并发取样（内部会并发跑合装脚本） ----------
    neighbor = run_shell("run_neighbor_isolation.sh", log_name="accept_neighbor.log", timeout=420)
    neighbor_report = load_json("data/runs/neighbor_isolation_report.json") if (
        RUNS / "neighbor_isolation_report.json").exists() else {}
    report["neighbor_isolation"] = {
        "rc": neighbor["rc"], "marker_pass": "NEIGHBOR_ISOLATION_PASS" in neighbor["tail"] or neighbor_report.get("pass", False),
        "report_pass": neighbor_report.get("pass", False),
        "checks": neighbor_report.get("checks", {}),
    }
    if neighbor["rc"] != 0 or not neighbor_report.get("pass"):
        failures.append("邻核隔离/双线程并发取样验收未通过")

    # ---- 阶段五：两道硬件门（波形 + 综合无锁存） ---------------------------
    gates = check_hardware_gates()
    report["hardware_gates"] = gates
    if not gates["waveform_gate_green"]:
        failures.append(f"时序采样波形门未绿：{gates}")
    if not gates["synth_gate_green"]:
        failures.append(f"综合净查无锁存门未绿：{gates}")

    report["stage_runs"] = stage_runs
    report["cross_compare"] = cross
    report["failures"] = failures
    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    report["pass"] = not failures

    out = RUNS / "batch_acceptance_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 72)
    print(f"ACCEPTANCE initial_rule={initial_rule} samples={total_sets} "
          f"(combined={combined}+single=1)")
    print(f"FLIP allred={flip['allred_codes']} cut={flip['cut_codes']} "
          f"opposite={flip['opposite_ledgers']}")
    print(f"CROSS_COMPARE " + "; ".join(
        f"{c['rule']}:compared={c['compared_samples']},mismatches={len(c['mismatches'])}"
        for c in cross))
    print(f"COLD_START switch-> {opposite}: ok={report['cold_start_switch']['ok']}")
    print(f"NEIGHBOR_ISOLATION pass={report['neighbor_isolation']['report_pass']}")
    print(f"HARDWARE_GATES wave={gates['waveform_gate_green']}({gates['wave_samples']}WAVE) "
          f"synth={gates['synth_gate_green']}(latch={gates['latch_hits']},loop={gates['loop_hits']})")
    print(f"REPORT {out.relative_to(ROOT)}")
    if failures:
        for f in failures:
            print(f"ACCEPT_FAIL_ITEM {f}")
        print("BATCH_ACCEPTANCE_FAIL")
        return 1
    print("BATCH_ACCEPTANCE_PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
