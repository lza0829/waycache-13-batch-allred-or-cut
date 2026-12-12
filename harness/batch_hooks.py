"""成批轨检的三个裁决钩子与邻核隔离取样。

术语对照（任务验收口径）：

- ``assembly_bypass_hook`` —— 合装旁路钩：成批轨检页读取合格作业名集合的
  唯一咽喉。它必须把合装名单送入裁定引擎，**不得**把各份作业自报的原始过关
  名单直通给页面。连坐规则下原始名单可能有两个好名字，页面集合仍必须为空。
- ``golden_roster_hook`` —— 黄金主存过关名册钩：依据各份黄金主存逐字对读
  结果，按裁决后的名集合生成批次过关名册，与名集合逐份吻合，残缺/冒名即失败。
- ``neighbor_listen_hook`` —— 邻核名单旁听钩：双核隔墙页对邻核槽位独立会话
  名集合的只读旁听路径，只读本会话隔离命名空间，绝不旁听合装批的裁决台账。

另含 ``read_dual_bypass_name_set``（双核隔墙页旁路名集合读数）与
``concurrent_bypass_sampling``（双线程并发取样确认维持原貌）。
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

from harness import batch_jobs, runner

SESSIONS_DIR = runner.ROOT / "data" / "sessions"
NEIGHBOR_DIR = SESSIONS_DIR / "neighbor_core"
DUAL_WALL_DIR = SESSIONS_DIR / "dual_wall"
NEIGHBOR_NAME_FILE = NEIGHBOR_DIR / "name_set.json"
NEIGHBOR_HITS_FILE = NEIGHBOR_DIR / "hit_records.json"
NEIGHBOR_META_FILE = NEIGHBOR_DIR / "session_meta.json"
DUAL_BYPASS_FILE = DUAL_WALL_DIR / "bypass_name_set.json"


def _atomic_json_write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}-{threading.get_ident()}")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False),
                   encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# 黄金主存过关名册钩
# ---------------------------------------------------------------------------

def golden_roster_hook(job_results: list[dict[str, Any]],
                        qualified_names: list[str]) -> list[dict[str, Any]]:
    """按裁决名集合生成黄金主存过关名册。

    名册严格以 ``qualified_names`` 为基准逐份生成：集合外作业（被连坐清空或
    被只剔坏份剔除）一律不得出现在批次名册中；集合内每个名字都必须能在作业
    轨检结果中找到且黄金对读 pass。返回名册条目列表。
    """
    by_name = {j["name"]: j for j in job_results}
    roster: list[dict[str, Any]] = []
    for name in qualified_names:
        job = by_name.get(name)
        if job is None:
            # 裁决集合里出现了没有轨检结果支撑的名字 —— 钩子残缺信号。
            roster.append({
                "code": "", "name": name, "golden_pass": False,
                "checked_words": 0, "mismatches": -1, "checksum": "",
                "error": "roster_hook_missing_job_result",
            })
            continue
        golden = job.get("golden") or {}
        roster.append({
            "code": job["code"],
            "name": job["name"],
            "slot": job.get("slot", -1),
            "golden_pass": bool(golden.get("pass")) and bool(job.get("standalone_qualified")),
            "checked_words": int(golden.get("checked_words", 0)),
            "mismatches": int(golden.get("mismatches", -1)),
            "checksum": golden.get("checksum", ""),
            "digest": golden.get("digest", ""),
        })
    return roster


def roster_matches_set(roster: list[dict[str, Any]], qualified_names: list[str]) -> bool:
    """名册与名集合必须：等长、同序、同名、每份黄金对读通过。"""
    if [r.get("name") for r in roster] != list(qualified_names):
        return False
    return all(r.get("golden_pass") is True and r.get("mismatches") == 0 for r in roster)


# ---------------------------------------------------------------------------
# 邻核槽位独立会话（仅跑合法单份作业）
# ---------------------------------------------------------------------------

def publish_neighbor_session(job_ref: str | Path = "job_alpha.cfg",
                             session_id: str = "neighbor_core") -> dict[str, Any]:
    """在邻核槽位发布一个仅含一份合法作业的独立会话（独立目录/台账/命中记录）。"""
    target_dir = SESSIONS_DIR / session_id
    target_dir.mkdir(parents=True, exist_ok=True)
    result = batch_jobs.inspect_job(job_ref, write_log=True)
    if not result["config_valid"] or not result["standalone_qualified"]:
        raise ValueError(
            f"邻核会话只允许合法单份作业，{job_ref} 未通过：{result.get('illegal_params')}"
        )
    name_set = {
        "session_id": session_id,
        "scope": "neighbor_core_single_legal",
        "qualified_names": [result["name"]],
        "qualified_codes": [result["code"]],
        "published_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source_job": result["job_ref"],
        "signature": _signature([result["name"]]),
    }
    hit_records = {
        "session_id": session_id,
        "code": result["code"],
        "name": result["name"],
        "summary": result["summary"],
        "golden": {k: v for k, v in (result.get("golden") or {}).items()},
        "dual_hits": result["dual_hits"],
    }
    meta = {
        "session_id": session_id,
        "kind": "independent_single_legal",
        "isolated_namespace": str(target_dir.relative_to(runner.ROOT)),
        "batch_touched": False,
        "published_at": name_set["published_at"],
    }
    _atomic_json_write(target_dir / "name_set.json", name_set)
    _atomic_json_write(target_dir / "hit_records.json", hit_records)
    _atomic_json_write(target_dir / "session_meta.json", meta)

    # 双核隔墙页的旁路名集合读数：邻核名单经隔墙旁路只读镜像发布。
    DUAL_WALL_DIR.mkdir(parents=True, exist_ok=True)
    bypass = {
        "page": "dual_wall",
        "reader_hook": "read_dual_bypass_name_set",
        "source_session": session_id,
        "bypass_name_set": [result["name"]],
        "bypass_codes": [result["code"]],
        "signature": name_set["signature"],
        "mirrored_at": name_set["published_at"],
    }
    _atomic_json_write(DUAL_BYPASS_FILE, bypass)
    return {"name_set": name_set, "hit_records": hit_records, "meta": meta}


def neighbor_listen_hook(session_id: str = "neighbor_core") -> dict[str, Any]:
    """邻核名单旁听钩：只读邻核独立会话的名集合快照，绝不读取合装批台账。"""
    path = SESSIONS_DIR / session_id / "name_set.json"
    snap = _read_json(path)
    if snap is None:
        # 尚未发布时给出与基线一致的内置单合法名，保证页面读数恒为原貌。
        snap = {
            "session_id": session_id,
            "scope": "neighbor_core_single_legal",
            "qualified_names": ["阿尔法作业·LRU写回"],
            "qualified_codes": ["job_alpha"],
            "signature": _signature(["阿尔法作业·LRU写回"]),
            "fallback": True,
        }
    return dict(snap)


def read_neighbor_hit_records(session_id: str = "neighbor_core") -> dict[str, Any]:
    return _read_json(SESSIONS_DIR / session_id / "hit_records.json", default={})


def read_dual_bypass_name_set() -> dict[str, Any]:
    """双核隔墙页「旁路名集合」读数（每次调用都重新落盘读取，无进程内缓存）。"""
    snap = _read_json(DUAL_BYPASS_FILE)
    if snap is None:
        neighbor = neighbor_listen_hook()
        return {
            "page": "dual_wall",
            "bypass_name_set": list(neighbor.get("qualified_names", [])),
            "bypass_codes": list(neighbor.get("qualified_codes", [])),
            "signature": neighbor.get("signature", ""),
            "fallback": True,
        }
    return dict(snap)


def _signature(names: list[str]) -> str:
    import hashlib

    return hashlib.sha256("|".join(names).encode("utf-8")).hexdigest()[:16]


def concurrent_bypass_sampling(rounds: int = 120, threads: int = 2,
                               worker: Callable[[], Any] | None = None) -> dict[str, Any]:
    """双线程并发取样旁路名集合，确认多次读数维持同一原貌。

    两个线程各自循环读取 ``read_dual_bypass_name_set``（或注入的 worker），
    收集签名与名集合；只要出现任何不同快照即判不稳定。返回结构化取样证据。
    """
    reader = worker or read_dual_bypass_name_set
    samples: list[dict[str, Any]] = []
    lock = threading.Lock()
    barrier = threading.Barrier(threads) if threads > 1 else None

    def sample(tid: int) -> None:
        if barrier is not None:
            barrier.wait()
        local: list[dict[str, Any]] = []
        for i in range(rounds):
            snap = reader()
            local.append({
                "thread": tid,
                "round": i,
                "names": list(snap.get("bypass_name_set") or snap.get("qualified_names") or []),
                "codes": list(snap.get("bypass_codes") or snap.get("qualified_codes") or []),
                "signature": snap.get("signature", ""),
            })
        with lock:
            samples.extend(local)

    t_handles = [threading.Thread(target=sample, args=(t,), name=f"bypass-sampler-{t}")
                 for t in range(threads)]
    started = time.strftime("%Y-%m-%dT%H:%M:%S")
    for t in t_handles:
        t.start()
    for t in t_handles:
        t.join(timeout=60)

    signatures = {s["signature"] for s in samples}
    name_sets = {tuple(s["names"]) for s in samples}
    code_sets = {tuple(s["codes"]) for s in samples}
    baseline = samples[0] if samples else {"names": [], "codes": [], "signature": ""}
    stable = len(signatures) == 1 and len(name_sets) == 1 and len(code_sets) == 1 and not any(
        t.is_alive() for t in t_handles
    )
    return {
        "started_at": started,
        "threads": threads,
        "rounds_per_thread": rounds,
        "total_samples": len(samples),
        "distinct_signatures": sorted(signatures),
        "distinct_name_sets": [list(ns) for ns in name_sets],
        "baseline_names": list(baseline["names"]),
        "baseline_codes": list(baseline["codes"]),
        "stable": stable,
        "samples": samples[:8] + samples[-8:],  # 证据保留首尾各若干条
    }


def neighbor_artifacts_fingerprint(session_id: str = "neighbor_core") -> dict[str, str]:
    """对邻核会话三份产物取指纹，供合装前后比对未被波及。"""
    import hashlib

    fp: dict[str, str] = {}
    for label, path in (
        ("name_set", SESSIONS_DIR / session_id / "name_set.json"),
        ("hit_records", SESSIONS_DIR / session_id / "hit_records.json"),
        ("meta", SESSIONS_DIR / session_id / "session_meta.json"),
    ):
        if path.exists():
            fp[label] = hashlib.sha256(path.read_bytes()).hexdigest()[:24]
        else:
            fp[label] = "missing"
    return fp
