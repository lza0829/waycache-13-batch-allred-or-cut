#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""邻核槽位独立会话隔离 + 双核隔墙旁路名集合双线程并发取样验收。

流程：
1. 发布邻核唯一合法单份作业会话（独立 data/sessions/neighbor_core 命名空间）；
2. 记录三份邻核产物指纹；
3. 并发发起本轮合装（脚本一 allred + 脚本二 cut 两个子进程），
   同时由两个采样线程反复读取双核隔墙页旁路名集合；
4. 合装结束后比对邻核产物指纹与旁听读数，确认名集合/双路命中记录原貌未受波及；
5. 写出 data/runs/neighbor_isolation_report.json 并给出 NEIGHBOR_ISOLATION_PASS。
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from harness import batch_hooks  # noqa: E402


def run_cmd(cmd: list[str], log_path: Path) -> tuple[int, str]:
    with log_path.open("w", encoding="utf-8") as fh:
        proc = subprocess.run(cmd, cwd=str(ROOT), stdout=fh, stderr=subprocess.STDOUT,
                              text=True, timeout=300)
    return proc.returncode, log_path.read_text(encoding="utf-8", errors="replace")


def main() -> int:
    report: dict = {"started_at": time.strftime("%Y-%m-%dT%H:%M:%S")}

    # 1) 邻核独立会话（仅合法单份）
    pub = batch_hooks.publish_neighbor_session("job_alpha.cfg")
    baseline_names = pub["name_set"]["qualified_names"]
    baseline_codes = pub["name_set"]["qualified_codes"]
    baseline_hits_summary = pub["hit_records"]["summary"]
    fp_before = batch_hooks.neighbor_artifacts_fingerprint()

    # 2) 并发合装：两套独立轨检脚本各跑一个规则（子进程，真实落盘台账）
    batch_logs = ROOT / "data" / "runs"
    batch_logs.mkdir(parents=True, exist_ok=True)
    jobs = [
        (["sh", str(ROOT / "scripts" / "run_batch_ruling.sh"), "batch_allred"],
         batch_logs / "neighbor_concurrent_a.log"),
        (["sh", str(ROOT / "scripts" / "run_batch_ledger.sh"), "batch_cut"],
         batch_logs / "neighbor_concurrent_b.log"),
    ]
    batch_results: dict[str, dict] = {}
    threads: list[threading.Thread] = []

    def launch(idx: int, cmd: list[str], log_path: Path) -> None:
        rc, text = run_cmd(cmd, log_path)
        batch_results[f"batch_{idx}"] = {
            "cmd": " ".join(cmd), "rc": rc,
            "marker_a_pass": "BATCH_TRACK_SCRIPT_A_PASS" in text,
            "marker_b_pass": "BATCH_TRACK_SCRIPT_B_PASS" in text,
        }

    for i, (cmd, logp) in enumerate(jobs):
        t = threading.Thread(target=launch, args=(i, cmd, logp), name=f"batch-driver-{i}")
        threads.append(t)
        t.start()

    # 3) 双线程并发取样旁路名集合（与合装同时进行）
    sampling = batch_hooks.concurrent_bypass_sampling(rounds=150, threads=2)

    for t in threads:
        t.join(timeout=320)

    # 4) 合装后复查邻核
    fp_after = batch_hooks.neighbor_artifacts_fingerprint()
    listen = batch_hooks.neighbor_listen_hook()
    hits_after = batch_hooks.read_neighbor_hit_records()
    bypass_after = batch_hooks.read_dual_bypass_name_set()

    fp_unchanged = fp_before == fp_after
    listen_ok = (listen.get("qualified_names") == baseline_names
                 and listen.get("qualified_codes") == baseline_codes)
    hits_ok = hits_after.get("summary") == baseline_hits_summary and (
        hits_after.get("golden") or {}).get("mismatches") == 0
    bypass_ok = bypass_after.get("bypass_name_set") == baseline_names
    batch_ok = all(v["rc"] == 0 and (v["marker_a_pass"] or v["marker_b_pass"])
                   for v in batch_results.values())

    checks = {
        "bypass_concurrent_stable": sampling["stable"],
        "bypass_samples": sampling["total_samples"],
        "bypass_distinct_sets": sampling["distinct_name_sets"],
        "neighbor_fingerprint_unchanged": fp_unchanged,
        "fingerprint_before": fp_before,
        "fingerprint_after": fp_after,
        "neighbor_listen_matches_baseline": listen_ok,
        "neighbor_hit_records_unchanged": hits_ok,
        "dual_bypass_read_matches": bypass_ok,
        "concurrent_batch_scripts_pass": batch_ok,
        "batch_results": batch_results,
        "baseline_names": baseline_names,
        "baseline_codes": baseline_codes,
        "baseline_hit_summary": baseline_hits_summary,
    }
    report["checks"] = checks
    report["sampling_summary"] = {k: v for k, v in sampling.items() if k != "samples"}
    report["pass"] = all([
        sampling["stable"], fp_unchanged, listen_ok, hits_ok, bypass_ok, batch_ok,
    ])
    out = ROOT / "data" / "runs" / "neighbor_isolation_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"NEIGHBOR_BASELINE names={baseline_names} codes={baseline_codes}")
    print(f"NEIGHBOR_SAMPLING total={sampling['total_samples']} stable={sampling['stable']} "
          f"distinct_sets={sampling['distinct_name_sets']}")
    print(f"NEIGHBOR_FP unchanged={fp_unchanged} before={fp_before} after={fp_after}")
    print(f"NEIGHBOR_LISTEN ok={listen_ok} HITS ok={hits_ok} BYPASS ok={bypass_ok}")
    print(f"NEIGHBOR_BATCH {json.dumps(batch_results, ensure_ascii=False)}")
    print(f"NEIGHBOR_REPORT {out.relative_to(ROOT)}")
    if report["pass"]:
        print("NEIGHBOR_ISOLATION_PASS")
        return 0
    print("NEIGHBOR_ISOLATION_FAIL")
    return 1


if __name__ == "__main__":
    sys.exit(main())
