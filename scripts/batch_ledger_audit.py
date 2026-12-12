#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""成批轨检 · 独立台账复核脚本（轨检脚本二）。

本脚本与 ``harness.batch_cli``（轨检脚本一）刻意独立实现：
- 不导入 harness / policies 任何模块，仅用 Python 标准库；
- 自带 cfg 解析、非法参数校验、二路组相联缓存 + 黄金主存轨迹模型；
- 自带两套规则裁决与权威预期台账；
- 对全部合装样本逐套复现，写出 data/runs/batch_matrix_b.json。

用法：
    python3 scripts/batch_ledger_audit.py [batch_allred|batch_cut] [--report PATH]

退出码 0 且输出 BATCH_TRACK_SCRIPT_B_PASS 表示该规则下全部样本台账吻合。
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JOBS_DIR = ROOT / "configs" / "batch_jobs"
ASM_DIR = ROOT / "configs" / "batch_assemblies"
DEFAULT_REPORT = ROOT / "data" / "runs" / "batch_matrix_b.json"
U32 = 0xFFFFFFFF

RULE_ALLRED = "batch_allred"
RULE_CUT = "batch_cut"
LABELS = {RULE_ALLRED: "连坐清空", RULE_CUT: "只剔坏份"}

# ---- 独立预期台账（与脚本一各自固化同一份任务口径） -----------------------
EXPECT = {
    "single_legal_alpha": {RULE_ALLRED: ["job_alpha"], RULE_CUT: ["job_alpha"]},
    "mix_2ok_1bad_head": {RULE_ALLRED: [], RULE_CUT: ["job_alpha", "job_beta"]},
    "mix_2ok_1bad_mid": {RULE_ALLRED: [], RULE_CUT: ["job_alpha", "job_beta"]},
    "mix_2ok_1bad_tail": {RULE_ALLRED: [], RULE_CUT: ["job_alpha", "job_beta"]},
    "mix_1ok_2bad_legal_tail": {RULE_ALLRED: [], RULE_CUT: ["job_gamma"]},
    "mix_1ok_2bad_legal_mid": {RULE_ALLRED: [], RULE_CUT: ["job_gamma"]},
    "mix_1ok_2bad_legal_head": {RULE_ALLRED: [], RULE_CUT: ["job_gamma"]},
}
EXPECT_BAD = {
    "single_legal_alpha": [],
    "mix_2ok_1bad_head": ["job_bad_ways"],
    "mix_2ok_1bad_mid": ["job_bad_ways"],
    "mix_2ok_1bad_tail": ["job_bad_ways"],
    "mix_1ok_2bad_legal_tail": ["job_bad_ways", "job_bad_timing"],
    "mix_1ok_2bad_legal_mid": ["job_bad_ways", "job_bad_timing"],
    "mix_1ok_2bad_legal_head": ["job_bad_repl", "job_bad_timing"],
}
ASSEMBLY_ORDER = list(EXPECT.keys())


# ---- 规则解析（与脚本一相同的优先级，但独立读盘） -------------------------
def resolve_rule(arg: str | None) -> str:
    if arg:
        rid = arg.strip().lower().replace("-", "_")
        alias = {"allred": RULE_ALLRED, "all_red": RULE_ALLRED, "cut": RULE_CUT,
                 "cut_bad_only": RULE_CUT, "连坐清空": RULE_ALLRED, "只剔坏份": RULE_CUT}
        rid = alias.get(rid, rid)
        if rid not in (RULE_ALLRED, RULE_CUT):
            raise SystemExit(f"B_SCRIPT_RULE_FAIL 未知规则 {arg}")
        return rid
    env = os.environ.get("BATCH_RULE", "").strip()
    if env:
        return resolve_rule(env)
    for f in (ROOT / "data" / "runs" / "batch_state" / "active_rule",
              ROOT / "policies" / "active_rule"):
        if f.exists():
            token = f.read_text(encoding="utf-8").strip().splitlines()[0].strip()
            if token:
                return resolve_rule(token)
    return RULE_ALLRED


# ---- 配置解析与校验（独立实现） -------------------------------------------
def parse_cfg(path: Path) -> dict[str, str]:
    kv: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        kv[k.strip()] = v.strip()
    return kv


def validate(kv: dict[str, str]) -> list[str]:
    errs: list[str] = []
    if not kv.get("name"):
        errs.append("missing:name")
    code = kv.get("code", "")
    if not code or not all(c.islower() or c.isdigit() or c == "_" for c in code):
        errs.append(f"bad_code:{code}")
    exact = {"ways": 2, "sets": 16, "line_words": 4,
             "addr_word_bits": 14, "strb_bits": 4}
    for key, want in exact.items():
        if key in kv:
            try:
                if int(kv[key]) != want:
                    errs.append(f"ILLEGAL_PARAM {key}={kv[key]} want={want}")
            except ValueError:
                errs.append(f"ILLEGAL_PARAM {key}={kv[key]} not_int")
    if "mem_latency" in kv:
        try:
            lat = int(kv["mem_latency"])
            if not 1 <= lat <= 10:
                errs.append(f"ILLEGAL_PARAM mem_latency={lat} range=1..10")
        except ValueError:
            errs.append("ILLEGAL_PARAM mem_latency not_int")
    enums = {"repl": {"lru", "way0_pin"},
             "write_policy": {"write_back", "write_through"},
             "write_alloc": {"alloc", "no_alloc"},
             "trace": {"canonical_dual_hit"}}
    for key, allowed in enums.items():
        if key in kv and kv[key] not in allowed:
            errs.append(f"ILLEGAL_PARAM {key}={kv[key]} enum={sorted(allowed)}")
    return errs


# ---- 独立的 canonical 双路命中 + 黄金主存模型（函数式紧凑实现） -------------
def inspect(kv: dict[str, str]) -> dict:
    """返回 {qualified, hits_count, errors, golden_mismatch, checksum}。"""
    lat = int(kv.get("mem_latency", "3"))
    golden = [(0xA5000000 | i) & U32 for i in range(1024)]
    slow = list(golden)
    # cache[set][way] = None 或 [tag, dirty, base, [w0..w3], tick]
    cache: dict[int, list[list | None]] = {s: [None, None] for s in range(16)}
    tick = 0
    stat = {"req": 0, "rd_hit": 0, "wr_hit": 0, "miss": 0, "wb": 0, "errors": 0}

    def decode(a: int):
        return (a >> 6) & 0xFF, (a >> 2) & 0xF, a & 3

    def lookup(s: int, tag: int):
        for w, line in enumerate(cache[s]):
            if line is not None and line[0] == tag:
                return w, line
        return -1, None

    def allocate(s: int, tag: int, base: int):
        nonlocal tick
        for w, line in enumerate(cache[s]):
            if line is None:
                cache[s][w] = [tag, False, base,
                               [slow[base + o] & U32 for o in range(4)], tick]
                return w, cache[s][w]
        # 两路满：LRU 牺牲（本轨迹不触发，保留真实逻辑）
        w = min(range(2), key=lambda x: cache[s][x][4])  # type: ignore[index]
        victim = cache[s][w]  # type: ignore[index]
        if victim[1]:
            for o in range(4):
                slow[(victim[2] + o) & 0x3FF] = victim[3][o]
            stat["wb"] += 1
        cache[s][w] = [tag, False, base, [slow[base + o] & U32 for o in range(4)], tick]
        return w, cache[s][w]

    def do_read(a: int, exp_hit: int):
        nonlocal tick
        stat["req"] += 1
        tick += 1
        tag, s, off = decode(a)
        w, line = lookup(s, tag)
        if line is None:
            stat["miss"] += 1
            base = a & 0xFFFC
            w, line = allocate(s, tag, base)
            hit = 0
        else:
            line[4] = tick  # type: ignore[index]
            stat["rd_hit"] += 1
            hit = 1
        got = line[3][off] & U32  # type: ignore[index]
        exp = golden[a & 0x3FF]
        if got != exp or hit != exp_hit:
            stat["errors"] += 1

    def do_write(a: int, data: int, strb: int, exp_hit: int):
        nonlocal tick
        stat["req"] += 1
        tick += 1
        tag, s, off = decode(a)
        gi = a & 0x3FF
        # 黄金参考合并（逐字节）
        cur = golden[gi]
        for b in range(4):
            if strb & (1 << b):
                shift = 8 * b
                cur = (cur & ~(0xFF << shift)) | ((data >> shift) & 0xFF) << shift
        golden[gi] = cur & U32
        w, line = lookup(s, tag)
        if line is None:
            stat["miss"] += 1
            base = a & 0xFFFC
            w, line = allocate(s, tag, base)
            hit = 0
        else:
            line[4] = tick  # type: ignore[index]
            stat["wr_hit"] += 1
            hit = 1
        # 缓存行内字同样按掩码合并
        old = line[3][off]  # type: ignore[index]
        merged = old
        for b in range(4):
            if strb & (1 << b):
                shift = 8 * b
                merged = (merged & ~(0xFF << shift)) | ((data >> shift) & 0xFF) << shift
        line[3][off] = merged & U32  # type: ignore[index]
        line[1] = True  # type: ignore[index]
        if hit != exp_hit:
            stat["errors"] += 1

    # 与 tb_basic_rw.v 同序轨迹
    do_read(0x000C, 0)
    do_read(0x000D, 1)
    do_read(0x000E, 1)
    do_read(0x000F, 1)
    do_read(0x004C, 0)
    do_read(0x000C, 1)
    do_read(0x004F, 1)
    do_write(0x000D, 0xDEADBEEF, 0b1111, 1)
    do_write(0x000D, 0x00112200, 0b0110, 1)
    do_read(0x000D, 1)
    do_write(0x0014, 0x55AA1234, 0b1101, 0)
    do_read(0x0014, 1)
    do_read(0x0017, 1)
    # 全片冲刷脏行
    stat["req"] += 1
    for s in range(16):
        for w in range(2):
            line = cache[s][w]
            if line is not None and line[1]:
                for o in range(4):
                    slow[(line[2] + o) & 0x3FF] = line[3][o]
                line[1] = False
                stat["wb"] += 1
    mismatch = sum(1 for i in range(256) if slow[i] != golden[i])
    checksum = 0
    for i in range(256):
        checksum = (checksum + golden[i] + (slow[i] << 1)) & U32
    qualified = stat["errors"] == 0 and mismatch == 0 and stat["wb"] == 2
    return {"qualified": qualified, "stat": stat, "mismatch": mismatch,
            "checksum": f"{checksum:08x}", "latency": lat}


# ---- 合装执行与裁决 -------------------------------------------------------
def load_assembly(aid: str) -> dict:
    return json.loads((ASM_DIR / f"{aid}.json").read_text(encoding="utf-8"))


def run() -> int:
    rule = resolve_rule(sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else None)
    report_path = DEFAULT_REPORT
    if "--report" in sys.argv:
        report_path = Path(sys.argv[sys.argv.index("--report") + 1])
    entries = []
    problems = []
    name_by_code: dict[str, str] = {}

    for aid in ASSEMBLY_ORDER:
        asm = load_assembly(aid)
        jobs = []
        bad_codes = []
        for slot in asm["slots"]:
            cfg_path = JOBS_DIR / slot["job"]
            kv = parse_cfg(cfg_path)
            name_by_code[kv["code"]] = kv["name"]
            errs = validate(kv)
            if errs:
                jobs.append({"code": kv["code"], "name": kv["name"], "ok": False,
                             "errors": errs})
                bad_codes.append(kv["code"])
                continue
            track = inspect(kv)
            jobs.append({"code": kv["code"], "name": kv["name"], "ok": track["qualified"],
                         "track": track})
            if not track["qualified"]:
                bad_codes.append(kv["code"])
        raw = [j["name"] for j in jobs if j["ok"]]
        if rule == RULE_CUT:
            kept = [j for j in jobs if j["ok"]]
        else:
            kept = [] if any(not j["ok"] for j in jobs) else [j for j in jobs if j["ok"]]
        q_codes = [j["code"] for j in kept]
        q_names = [j["name"] for j in kept]
        roster = [{"code": j["code"], "name": j["name"],
                   "golden_pass": bool(j["ok"] and (j.get("track") or {}).get("mismatch", 1) == 0),
                   "checksum": (j.get("track") or {}).get("checksum", "")} for j in kept]
        roster_ok = all(r["golden_pass"] for r in roster) and [r["name"] for r in roster] == q_names
        entry = {
            "assembly_id": aid, "rule": rule,
            "qualified_names": q_names, "qualified_codes": q_codes,
            "golden_roster_names": [r["name"] for r in roster],
            "golden_roster": roster,
            "raw_qualified_names": raw,
            "bad_codes": bad_codes,
            "consistency_ok": roster_ok,
        }
        entries.append(entry)
        exp_codes = EXPECT[aid][rule]
        if q_codes != exp_codes:
            problems.append(f"{aid}[{rule}] B 脚本集合 {q_codes} != 预期 {exp_codes}")
        if bad_codes != EXPECT_BAD[aid]:
            problems.append(f"{aid}[{rule}] B 脚本坏份 {bad_codes} != 预期 {EXPECT_BAD[aid]}")
        if not roster_ok:
            problems.append(f"{aid}[{rule}] B 脚本名册不吻合")

    report = {"schema": "waycache.batch_matrix_b/v1", "script": "scripts/batch_ledger_audit.py",
              "rule": rule, "rule_label": LABELS[rule],
              "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
              "sample_count": len(entries), "entries": entries,
              "all_consistent": all(e["consistency_ok"] for e in entries)}
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"LEDGER_B rule={rule} label={LABELS[rule]} samples={len(entries)} report={report_path.relative_to(ROOT)}")
    for e in entries:
        print(f"  - {e['assembly_id']:<28} bad={','.join(e['bad_codes']) or '-':<22} "
              f"set={json.dumps(e['qualified_codes'], ensure_ascii=False)} roster_ok={e['consistency_ok']}")
    if problems:
        for p in problems:
            print(f"LEDGER_B_MISMATCH {p}")
        print(f"BATCH_TRACK_SCRIPT_B_FAIL rule={rule}")
        return 1
    print(f"BATCH_TRACK_SCRIPT_B_PASS rule={rule} samples={len(entries)}")
    return 0


if __name__ == "__main__":
    sys.exit(run())
