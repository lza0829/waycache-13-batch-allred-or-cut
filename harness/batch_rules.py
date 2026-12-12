"""合装批跑的裁定规则引擎与合格作业名集合台账。

两套规则：

- ``batch_allred`` 连坐清空：合装名单中任一作业不满足单份合格（含非法配置），
  裁决集合为空集；全部合法时才保留全部合格名。
- ``batch_cut`` 只剔坏份：逐份剔除不合格作业，其余合格名按装入顺序保留，
  结果与坏份排位无关。

规则选择通过 ``--rule`` / 环境变量 ``BATCH_RULE`` / 持久化状态文件解析，
状态同时写入 ``data/runs/batch_state/active_rule``（运行态，挂载卷内）与
``policies/active_rule``（策略目录锚点），新进程冷启动读取同一规则。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from harness import batch_hooks, batch_jobs, runner

RULE_ALLRED = "batch_allred"
RULE_CUT = "batch_cut"
RULE_IDS = (RULE_ALLRED, RULE_CUT)
RULE_LABELS = {
    RULE_ALLRED: "连坐清空",
    RULE_CUT: "只剔坏份",
}
RULE_MARKS = {
    RULE_ALLRED: "ALLRED_CLEAR",
    RULE_CUT: "CUT_BAD_ONLY",
}

POLICIES_DIR = runner.ROOT / "policies"
POLICY_RULE_FILE = POLICIES_DIR / "active_rule"
STATE_DIR = runner.RUNS_DIR / "batch_state"
RUNTIME_RULE_FILE = STATE_DIR / "active_rule"

_BUILTIN_POLICIES: dict[str, dict[str, str]] = {
    RULE_ALLRED: {
        "policy_id": RULE_ALLRED,
        "name": "连坐清空",
        "rule": "allred_clear",
        "description": "任一作业非法或轨检未过，整批合格名集合退为空集，黄金名册同步为空。",
    },
    RULE_CUT: {
        "policy_id": RULE_CUT,
        "name": "只剔坏份",
        "rule": "cut_bad_only",
        "description": "仅剔除非法/不合格作业名，其余合格作业按装入顺序保留，与坏份排位无关。",
    },
}

DEFAULT_RULE = RULE_ALLRED


class RuleError(ValueError):
    pass


def normalize_rule(rule_id: str | None) -> str:
    if not rule_id:
        return ""
    rid = rule_id.strip().lower().replace("-", "_")
    aliases = {
        "allred": RULE_ALLRED, "all_red": RULE_ALLRED, "allred_clear": RULE_ALLRED,
        "连坐清空": RULE_ALLRED, "连坐": RULE_ALLRED, "清空": RULE_ALLRED,
        "cut": RULE_CUT, "cut_bad": RULE_CUT, "cut_bad_only": RULE_CUT,
        "只剔坏份": RULE_CUT, "剔坏": RULE_CUT, "只剔": RULE_CUT,
    }
    rid = aliases.get(rid, rid)
    if rid not in RULE_IDS:
        raise RuleError(f"未知裁定规则 {rule_id!r}，允许：{RULE_IDS}")
    return rid


def list_policies() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for rid in RULE_IDS:
        meta = dict(_BUILTIN_POLICIES[rid])
        pf = POLICIES_DIR / rid / "policy.json"
        if pf.exists():
            try:
                meta.update(json.loads(pf.read_text(encoding="utf-8")))
                meta["policy_file"] = str(pf.relative_to(runner.ROOT))
            except json.JSONDecodeError:
                meta["policy_file"] = str(pf)
        out.append(meta)
    return out


def _read_rule_file(path: Path) -> str:
    if not path.exists():
        return ""
    return normalize_rule(path.read_text(encoding="utf-8").strip().splitlines()[0].strip())


def resolve_rule(explicit: str | None = None) -> tuple[str, str]:
    """解析当前规则，返回 (rule_id, 来源)。

    优先级：显式参数 > 环境变量 BATCH_RULE > 运行态状态文件 > 策略锚点文件 > 默认。
    每次调用都重新读盘，保证冷启动新进程拿到持久化结果。
    """
    if explicit:
        return normalize_rule(explicit), "cli"
    env_rule = os.environ.get("BATCH_RULE", "").strip()
    if env_rule:
        return normalize_rule(env_rule), "env"
    runtime = _read_rule_file(RUNTIME_RULE_FILE)
    if runtime:
        return runtime, "runtime_state_file"
    anchor = _read_rule_file(POLICY_RULE_FILE)
    if anchor:
        return anchor, "policy_anchor_file"
    return DEFAULT_RULE, "builtin_default"


def persist_rule(rule_id: str) -> dict[str, Any]:
    """切换并持久化裁定规则（两个锚点同写，原子替换）。"""
    rid = normalize_rule(rule_id)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    POLICIES_DIR.mkdir(parents=True, exist_ok=True)
    payload = rid + "\n"
    for path in (RUNTIME_RULE_FILE, POLICY_RULE_FILE):
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, path)
    return {"active_rule": rid, "label": RULE_LABELS[rid],
            "state_file": str(RUNTIME_RULE_FILE.relative_to(runner.ROOT)),
            "anchor_file": str(POLICY_RULE_FILE.relative_to(runner.ROOT))}


def adjudicate(job_results: list[dict[str, Any]], rule_id: str) -> list[str]:
    """对逐份单份轨检结果执行规则裁决，返回裁决后的合格作业名集合（保序）。"""
    rid = normalize_rule(rule_id)
    qualified = [j["name"] for j in job_results if j.get("standalone_qualified")]
    if rid == RULE_CUT:
        return qualified
    if rid == RULE_ALLRED:
        # 任一作业（含非法配置份）未达单份合格规矩 → 整批连坐清空。
        if any(not j.get("standalone_qualified") for j in job_results):
            return []
        return qualified
    raise RuleError(f"未实现的规则 {rid}")


def assembly_bypass_hook(assembly: dict[str, Any], rule_id: str | None = None,
                         *, script_id: str = "harness.batch_rules") -> dict[str, Any]:
    """合装旁路钩：成批轨检页名集合的唯一裁决咽喉。

    流程：按槽位逐份独立轨检（单份规矩不变）→ 规则裁决名集合 →
    黄金名册钩逐份对账 → 组装台账。页面/API/脚本一律读本钩返回的
    ``qualified_names``，不得直连各份自报名单。
    """
    rid, source = resolve_rule(rule_id)
    jobs = batch_jobs.inspect_assembly_jobs(assembly)
    raw_names = [j["name"] for j in jobs if j.get("standalone_qualified")]
    qualified_names = adjudicate(jobs, rid)
    roster = batch_hooks.golden_roster_hook(jobs, qualified_names)
    roster_ok = batch_hooks.roster_matches_set(roster, qualified_names)

    bad_jobs = [
        {"slot": j.get("slot"), "code": j["code"], "name": j["name"],
         "verdict": j["verdict"], "illegal_params": j.get("illegal_params", [])}
        for j in jobs if not j.get("standalone_qualified")
    ]
    ledger = {
        "schema": "waycache.batch_ledger/v1",
        "script": script_id,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "cold_start": True,
        "rule": rid,
        "rule_label": RULE_LABELS[rid],
        "rule_mark": RULE_MARKS[rid],
        "rule_source": source,
        "assembly_id": assembly.get("assembly_id", ""),
        "assembly_title": assembly.get("title", ""),
        "assembly_kind": assembly.get("kind", ""),
        "position_of_bad": assembly.get("position_of_bad", ""),
        "load_order": [j["code"] for j in jobs],
        "jobs": jobs,
        "raw_qualified_names": raw_names,
        "qualified_names": qualified_names,
        "qualified_codes": [
            next((j["code"] for j in jobs if j["name"] == n), "") for n in qualified_names
        ],
        "golden_roster": roster,
        "golden_roster_names": [r["name"] for r in roster],
        "ruling_audit": {
            "bad_jobs": bad_jobs,
            "bad_count": len(bad_jobs),
            "triggered": bool(bad_jobs),
            "emptied": len(qualified_names) == 0 and bool(bad_jobs),
            "position_sensitive": False,
            "rule_semantics": (
                "任一坏份触发，集合退为空集" if rid == RULE_ALLRED
                else "仅剔除坏份，好作业按装入顺序保留"
            ),
        },
        "consistency": {
            "roster_matches_set": roster_ok,
            "no_claim_outside_set": all(
                r["name"] in qualified_names for r in roster
            ) and not any(
                j["name"] in qualified_names and not j.get("standalone_qualified") for j in jobs
            ),
            "name_set_is_ruled": qualified_names == adjudicate(jobs, rid),
            "ok": roster_ok,
        },
    }
    return ledger


def run_matrix(rule_id: str | None = None, *, write: bool = True,
               script_id: str = "harness.batch_cli") -> dict[str, Any]:
    """对全部合装样本在指定规则下复现，返回矩阵报告并落盘 JSON。"""
    rid, source = resolve_rule(rule_id)
    entries: list[dict[str, Any]] = []
    for assembly in batch_jobs.list_assemblies():
        ledger = assembly_bypass_hook(assembly, rid, script_id=script_id)
        entries.append({
            "assembly_id": ledger["assembly_id"],
            "assembly_title": ledger["assembly_title"],
            "rule": rid,
            "qualified_names": ledger["qualified_names"],
            "qualified_codes": ledger["qualified_codes"],
            "golden_roster_names": ledger["golden_roster_names"],
            "raw_qualified_names": ledger["raw_qualified_names"],
            "bad_codes": [b["code"] for b in ledger["ruling_audit"]["bad_jobs"]],
            "consistency_ok": ledger["consistency"]["ok"],
            "ledger_file": "",
        })
        if write:
            ledger_dir = batch_jobs.LEDGER_DIR
            ledger_dir.mkdir(parents=True, exist_ok=True)
            lf = ledger_dir / f"{ledger['assembly_id']}__{rid}.json"
            lf.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")
            entries[-1]["ledger_file"] = str(lf.relative_to(runner.ROOT))
    report = {
        "schema": "waycache.batch_matrix/v1",
        "script": script_id,
        "rule": rid,
        "rule_label": RULE_LABELS[rid],
        "rule_source": source,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "sample_count": len(entries),
        "entries": entries,
        "all_consistent": all(e["consistency_ok"] for e in entries),
    }
    if write:
        matrix_path = runner.RUNS_DIR / f"batch_matrix_{'a' if 'cli' in script_id else 'x'}.json"
        # 脚本一固定写 batch_matrix_a.json；独立脚本 B 自行写 batch_matrix_b.json。
        if script_id.endswith("script_a") or script_id == "harness.batch_cli":
            matrix_path = runner.RUNS_DIR / "batch_matrix_a.json"
        report["report_file"] = str(matrix_path.relative_to(runner.ROOT))
        matrix_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
