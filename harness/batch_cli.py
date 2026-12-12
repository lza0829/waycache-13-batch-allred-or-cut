"""成批轨检裁定命令行（独立轨检脚本一的 Python 入口）。

用法：
    python3 -m harness.batch_cli show-rule
    python3 -m harness.batch_cli set-rule batch_allred|batch_cut
    python3 -m harness.batch_cli list
    python3 -m harness.batch_cli inspect configs/batch_jobs/job_alpha.cfg
    python3 -m harness.batch_cli run --assembly mix_2ok_1bad_mid --rule batch_cut
    python3 -m harness.batch_cli matrix [--rule batch_allred|batch_cut]
    python3 -m harness.batch_cli neighbor-publish
    python3 -m harness.batch_cli neighbor-sample [--rounds 120] [--threads 2]

``matrix`` 会按 harness.batch_oracle 的权威台账逐套自检，全部吻合才打印
``BATCH_TRACK_SCRIPT_A_PASS`` 并以 0 退出。
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from harness import batch_hooks, batch_jobs, batch_oracle, batch_rules


def _print_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def cmd_show_rule(_args: argparse.Namespace) -> int:
    rid, source = batch_rules.resolve_rule()
    print(f"ACTIVE_RULE {rid} {batch_rules.RULE_LABELS[rid]} source={source}")
    print(f"STATE_FILE {batch_rules.RUNTIME_RULE_FILE}")
    print(f"ANCHOR_FILE {batch_rules.POLICY_RULE_FILE}")
    return 0


def cmd_set_rule(args: argparse.Namespace) -> int:
    try:
        info = batch_rules.persist_rule(args.rule)
    except batch_rules.RuleError as exc:
        print(f"RULE_SET_FAIL {exc}")
        return 2
    print(f"RULE_SET_OK active_rule={info['active_rule']} label={info['label']}")
    return 0


def cmd_list(_args: argparse.Namespace) -> int:
    for a in batch_jobs.list_assemblies():
        slots = ",".join(s["job"] for s in a.get("slots", []))
        print(f"ASSEMBLY {a['assembly_id']} | {a.get('title','')} | slots=[{slots}]")
    for p in batch_rules.list_policies():
        print(f"POLICY {p['policy_id']} | {p.get('name','')}")
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    result = batch_jobs.inspect_job(args.job)
    _print_json(result)
    if result["config_valid"] and result["standalone_qualified"]:
        print(f"JOB_STANDALONE_PASS {result['code']} {result['name']}")
        return 0
    print(f"JOB_STANDALONE_FAIL {result['code']} reasons={result['illegal_params']}")
    return 1


def cmd_run(args: argparse.Namespace) -> int:
    assembly = batch_jobs.load_assembly(args.assembly)
    ledger = batch_rules.assembly_bypass_hook(assembly, args.rule)
    if args.json:
        _print_json(ledger)
    print(
        f"LEDGER assembly={ledger['assembly_id']} rule={ledger['rule']} "
        f"qualified={json.dumps(ledger['qualified_names'], ensure_ascii=False)} "
        f"roster_ok={ledger['consistency']['ok']}"
    )
    return 0 if ledger["consistency"]["ok"] else 1


def _verify_matrix(report: dict[str, Any]) -> list[str]:
    """按权威预期表核对矩阵报告，返回不一致描述列表。"""
    problems: list[str] = []
    rule = report["rule"]
    by_id = {e["assembly_id"]: e for e in report["entries"]}
    all_ids = list(batch_oracle.EXPECTED_QUALIFIED_CODES.keys())
    if report["sample_count"] < batch_oracle.MIN_TOTAL_SETS:
        problems.append(f"样本数 {report['sample_count']} 少于最低要求 {batch_oracle.MIN_TOTAL_SETS}")
    for aid in all_ids:
        entry = by_id.get(aid)
        if entry is None:
            problems.append(f"{aid}: 报告缺失该样本")
            continue
        expected = batch_oracle.EXPECTED_QUALIFIED_CODES[aid][rule]
        if entry["qualified_codes"] != expected:
            problems.append(
                f"{aid}[{rule}]: 合格代码集合 {entry['qualified_codes']} != 预期 {expected}"
            )
        if entry["golden_roster_names"] != [
            _name_for_code(c) for c in entry["qualified_codes"]
        ]:
            problems.append(f"{aid}[{rule}]: 黄金名册名与集合不同序吻合")
        expected_bad = batch_oracle.EXPECTED_BAD_CODES.get(aid, [])
        if entry["bad_codes"] != expected_bad:
            problems.append(
                f"{aid}[{rule}]: 坏份识别 {entry['bad_codes']} != 预期 {expected_bad}"
            )
        if not entry["consistency_ok"]:
            problems.append(f"{aid}[{rule}]: 名册/集合一致性检查失败")
    return problems


def _name_for_code(code: str) -> str:
    for cfg_path in sorted(batch_jobs.BATCH_JOBS_DIR.glob("*.cfg")):
        cfg = batch_jobs.parse_job_config(cfg_path)
        if cfg.code == code:
            return cfg.name
    return code


def cmd_matrix(args: argparse.Namespace) -> int:
    report = batch_rules.run_matrix(args.rule, script_id="harness.batch_cli")
    problems = _verify_matrix(report)
    print(f"MATRIX rule={report['rule']} label={report['rule_label']} samples={report['sample_count']}")
    for e in report["entries"]:
        print(
            f"  - {e['assembly_id']:<28} bad={','.join(e['bad_codes']) or '-':<22} "
            f"set={json.dumps(e['qualified_codes'], ensure_ascii=False)} "
            f"roster_ok={e['consistency_ok']}"
        )
    if problems:
        for p in problems:
            print(f"MATRIX_MISMATCH {p}")
        print(f"BATCH_TRACK_SCRIPT_A_FAIL rule={report['rule']}")
        return 1
    print(f"BATCH_TRACK_SCRIPT_A_PASS rule={report['rule']} samples={report['sample_count']}")
    return 0


def cmd_neighbor_publish(_args: argparse.Namespace) -> int:
    info = batch_hooks.publish_neighbor_session()
    print(f"NEIGHBOR_PUBLISH names={info['name_set']['qualified_names']}")
    return 0


def cmd_neighbor_sample(args: argparse.Namespace) -> int:
    result = batch_hooks.concurrent_bypass_sampling(rounds=args.rounds, threads=args.threads)
    _print_json({k: v for k, v in result.items() if k != "samples"})
    if result["stable"]:
        print(f"NEIGHBOR_SAMPLE_PASS samples={result['total_samples']} stable=True")
        return 0
    print("NEIGHBOR_SAMPLE_FAIL 旁路读数出现分歧快照")
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="路存成批轨检裁定 CLI（脚本一）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("show-rule").set_defaults(func=cmd_show_rule)

    p_set = sub.add_parser("set-rule")
    p_set.add_argument("rule")
    p_set.set_defaults(func=cmd_set_rule)

    sub.add_parser("list").set_defaults(func=cmd_list)

    p_inspect = sub.add_parser("inspect")
    p_inspect.add_argument("job")
    p_inspect.set_defaults(func=cmd_inspect)

    p_run = sub.add_parser("run")
    p_run.add_argument("--assembly", required=True)
    p_run.add_argument("--rule", default=None)
    p_run.add_argument("--json", action="store_true")
    p_run.set_defaults(func=cmd_run)

    p_matrix = sub.add_parser("matrix")
    p_matrix.add_argument("--rule", default=None)
    p_matrix.set_defaults(func=cmd_matrix)

    sub.add_parser("neighbor-publish").set_defaults(func=cmd_neighbor_publish)

    p_sample = sub.add_parser("neighbor-sample")
    p_sample.add_argument("--rounds", type=int, default=120)
    p_sample.add_argument("--threads", type=int, default=2)
    p_sample.set_defaults(func=cmd_neighbor_sample)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except FileNotFoundError as exc:
        print(f"CLI_FILE_NOT_FOUND {exc}")
        return 2
    except Exception as exc:  # noqa: BLE001 - CLI 顶层兜底，保证脚本退出码可判
        print(f"CLI_ERROR {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
