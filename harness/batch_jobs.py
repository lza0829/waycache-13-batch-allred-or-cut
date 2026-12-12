"""微架构配置作业的装载、非法参数校验与单份轨检。

每份作业是 ``configs/batch_jobs/*.cfg`` 的 key=value 微架构配置；轨检内核以
与 ``tb/tb_basic_rw.v`` 完全同序的 canonical_dual_hit 轨迹驱动一个二路组相联
缓存模型，并维护黄金参考主存逐字对读。合法作业必须同时满足：

1. 配置参数通过结构/时序/枚举校验（非法配置在此被驳回，不进入轨迹）；
2. 双路命中轨迹的命中判定与读出字全部符合预期；
3. 终局冲刷后黄金主存 256 字逐字核对零误差。

这套单份通过规矩与既有六套 Verilog 激励的 ``SIM_PASS`` + 黄金对照语义一致，
合装裁决只在其输出之上做规则化集合裁决，不改动单份规矩。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from harness import runner

BATCH_JOBS_DIR = runner.ROOT / "configs" / "batch_jobs"
BATCH_ASSEMBLIES_DIR = runner.ROOT / "configs" / "batch_assemblies"
JOB_LOG_DIR = runner.RUNS_DIR / "batch_jobs"
LEDGER_DIR = runner.RUNS_DIR / "batch_ledgers"
MATRIX_DIR = runner.RUNS_DIR

_U32_MASK = 0xFFFFFFFF

# 配置参数合法域：与 rtl/waycache_top.v 的固定规格及 24 组 profile 取值对齐。
_INT_RULES: dict[str, tuple[int, int, int, str]] = {
    # key: (最小值, 最大值, 合法常量(若必须等于), 中文说明) —— 常量用 None 表示区间
    "ways": (2, 2, 2, "本工程固定二路组相联，ways 必须为 2"),
    "sets": (16, 16, 16, "组号字段为中间四位，sets 必须为 16"),
    "line_words": (4, 4, 4, "每行四字（低两位字偏移），line_words 必须为 4"),
    "addr_word_bits": (14, 14, 14, "字地址空间为 14 位，addr_word_bits 必须为 14"),
    "strb_bits": (4, 4, 4, "字节写掩码宽度为 4 位，strb_bits 必须为 4"),
    "mem_latency": (1, 10, None, "慢存延迟档位须在 1..10 拍（覆盖 1/3/6/10 档）"),
}
_ENUM_RULES: dict[str, set[str]] = {
    "repl": {"lru", "way0_pin"},
    "write_policy": {"write_back", "write_through"},
    "write_alloc": {"alloc", "no_alloc"},
    "trace": {"canonical_dual_hit"},
}
_REQUIRED = ("name", "code")
_CODE_RE = re.compile(r"^[a-z0-9_]+$")


@dataclass
class JobConfig:
    path: Path
    values: dict[str, str]
    name: str
    code: str
    validation_errors: list[str] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not self.validation_errors


def parse_job_config(path: str | Path) -> JobConfig:
    """解析一份作业 cfg 并执行参数合法性校验。"""
    p = Path(path)
    if not p.is_absolute():
        # 允许直接给作业文件名（相对 configs/batch_jobs）或相对 ROOT 的路径。
        candidate = BATCH_JOBS_DIR / p
        p = candidate if candidate.exists() else (runner.ROOT / p)
    values: dict[str, str] = {}
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        values[k.strip()] = v.strip()

    errors: list[str] = []
    name = values.get("name", "").strip()
    code = values.get("code", "").strip()
    for key in _REQUIRED:
        if not values.get(key):
            errors.append(f"ILLEGAL_PARAM missing:{key} 作业配置缺少必需字段 {key}")
    if code and not _CODE_RE.match(code):
        errors.append(f"ILLEGAL_PARAM code={code} 作业代码只允许小写字母/数字/下划线")

    for key, (lo, hi, exact, hint) in _INT_RULES.items():
        if key not in values:
            continue
        raw_val = values[key]
        try:
            iv = int(raw_val)
        except ValueError:
            errors.append(f"ILLEGAL_PARAM {key}={raw_val} {hint}（需要整数）")
            continue
        if exact is not None:
            if iv != exact:
                errors.append(f"ILLEGAL_PARAM {key}={iv} {hint}，收到 {iv}")
        elif not (lo <= iv <= hi):
            errors.append(f"ILLEGAL_PARAM {key}={iv} {hint}，收到 {iv}")

    for key, allowed in _ENUM_RULES.items():
        if key in values and values[key] not in allowed:
            errors.append(
                f"ILLEGAL_PARAM {key}={values[key]} 取值未定义，允许集合：{sorted(allowed)}"
            )

    return JobConfig(path=p, values=values, name=name or p.stem, code=code or p.stem,
                     validation_errors=errors)


# ---------------------------------------------------------------------------
# canonical_dual_hit 轨迹：与 tb/tb_basic_rw.v 的 13 个数据操作 + 终局冲刷同序。
# 每条记录给出地址/数据/掩码/预期命中，模型执行真实二路组相联查表与黄金主存合并。
# ---------------------------------------------------------------------------

def _masked_merge(cur: int, wdata: int, strb: int) -> int:
    out = cur & _U32_MASK
    if strb & 0x1:
        out = (out & 0xFFFFFF00) | (wdata & 0x000000FF)
    if strb & 0x2:
        out = (out & 0xFFFF00FF) | (wdata & 0x0000FF00)
    if strb & 0x4:
        out = (out & 0xFF00FFFF) | (wdata & 0x00FF0000)
    if strb & 0x8:
        out = (out & 0x00FFFFFF) | (wdata & 0xFF000000)
    return out & _U32_MASK


class _WayLine:
    __slots__ = ("valid", "tag", "dirty", "data", "lru_tick", "base")

    def __init__(self) -> None:
        self.valid = False
        self.tag = 0
        self.dirty = False
        self.data = [0, 0, 0, 0]
        self.lru_tick = 0
        self.base = 0


class CanonicalTrack:
    """二路组相联缓存 + 慢存/黄金主存的确定性事务模型。"""

    def __init__(self, mem_latency: int = 3) -> None:
        self.golden = [(0xA5000000 | i) & _U32_MASK for i in range(1024)]
        self.slow = list(self.golden)
        self.sets: dict[int, list[_WayLine]] = {
            s: [_WayLine(), _WayLine()] for s in range(16)
        }
        self.tick = 0
        self.mem_latency = mem_latency
        self.cycles = 0
        self.req = 0
        self.rd_hit = 0
        self.wr_hit = 0
        self.miss = 0
        self.wb_lines = 0
        self.maint = 0
        self.conflict = 0
        self.errors = 0
        self.hits: list[dict[str, Any]] = []

    def _decode(self, addr: int) -> tuple[int, int, int]:
        return (addr >> 6) & 0xFF, (addr >> 2) & 0xF, addr & 0x3

    def _lookup(self, set_idx: int, tag: int) -> tuple[_WayLine | None, int]:
        for way, line in enumerate(self.sets[set_idx]):
            if line.valid and line.tag == tag:
                return line, way
        return None, -1

    def _allocate(self, set_idx: int, tag: int, base: int) -> tuple[_WayLine, int]:
        ways = self.sets[set_idx]
        for way, line in enumerate(ways):
            if not line.valid:
                line.valid = True
                line.tag = tag
                line.dirty = False
                line.data = [self.slow[base + o] & _U32_MASK for o in range(4)]
                line.lru_tick = self.tick
                self.cycles += self.mem_latency  # 整行回填等待档位
                return line, way
        # 两路皆满：按 LRU 选牺牲路（本 canonical 轨迹不会走到）。
        victim_way = min(range(2), key=lambda w: ways[w].lru_tick)
        victim = ways[victim_way]
        self.conflict += 1
        if victim.dirty:
            self._writeback_line(set_idx, victim_way)
        victim.valid = True
        victim.tag = tag
        victim.dirty = False
        victim.data = [self.slow[base + o] & _U32_MASK for o in range(4)]
        victim.lru_tick = self.tick
        self.cycles += self.mem_latency
        return victim, victim_way

    def _writeback_line(self, set_idx: int, way: int) -> None:
        line = self.sets[set_idx][way]
        base = (set_idx << 2)  # 组号对应字地址基址：set<<2（tag 为 0 的行）
        # 注意：行基址必须包含标记位；调用方在冲刷时按行保存了 base。
        base = getattr(line, "base", base)
        for o in range(4):
            self.slow[(base + o) & 0x3FF] = line.data[o]
        line.dirty = False
        self.wb_lines += 1

    def read(self, addr: int, exp_hit: int, idx: int) -> None:
        self.req += 1
        self.tick += 1
        tag, set_idx, off = self._decode(addr)
        line, way = self._lookup(set_idx, tag)
        hit = line is not None
        if hit:
            assert line is not None
            line.lru_tick = self.tick
            self.rd_hit += 1
            rdata = line.data[off]
            hit_flag = 1
        else:
            self.miss += 1
            base = addr & 0xFFFC
            line, way = self._allocate(set_idx, tag, base)
            line.base = base  # type: ignore[attr-defined]
            rdata = line.data[off]
            hit_flag = 0
        expect = self.golden[addr & 0x3FF]
        ok = (rdata & _U32_MASK) == expect and hit_flag == exp_hit
        if not ok:
            self.errors += 1
        self.cycles += 2  # 请求/应答握手基线拍数
        self.hits.append({
            "idx": idx, "op": "READ", "addr": f"0x{addr:04x}",
            "tag": f"0x{tag:02x}", "set": str(set_idx), "off": str(off),
            "hit": str(hit_flag), "way": str(way),
            "rdata": f"0x{rdata:08x}", "expect": f"0x{expect:08x}",
            "strb": "0000", "ok": "1" if ok else "0",
        })

    def write(self, addr: int, wdata: int, strb: int, exp_hit: int, idx: int) -> None:
        self.req += 1
        self.tick += 1
        tag, set_idx, off = self._decode(addr)
        golden_idx = addr & 0x3FF
        self.golden[golden_idx] = _masked_merge(self.golden[golden_idx], wdata, strb)

        line, way = self._lookup(set_idx, tag)
        if line is None:
            # 写缺失：写分配，先整行回填再合并字节掩码。
            self.miss += 1
            base = addr & 0xFFFC
            line, way = self._allocate(set_idx, tag, base)
            line.base = base  # type: ignore[attr-defined]
            hit_flag = 0
        else:
            line.lru_tick = self.tick
            self.wr_hit += 1
            hit_flag = 1
        line.data[off] = _masked_merge(line.data[off], wdata, strb)
        line.dirty = True
        self.cycles += 2
        ok = hit_flag == exp_hit
        if not ok:
            self.errors += 1
        self.hits.append({
            "idx": idx, "op": "WRITE", "addr": f"0x{addr:04x}",
            "tag": f"0x{tag:02x}", "set": str(set_idx), "off": str(off),
            "hit": str(hit_flag), "way": str(way),
            "rdata": "", "wdata": f"0x{wdata:08x}", "expect": "",
            "strb": f"{strb:01x}", "ok": "1" if ok else "0",
        })

    def flush_all(self) -> None:
        self.req += 1
        self.maint += 1
        for set_idx in range(16):
            for way in range(2):
                line = self.sets[set_idx][way]
                if line.valid and line.dirty:
                    base = getattr(line, "base", (line.tag << 6) | (set_idx << 2))
                    line.base = base  # type: ignore[attr-defined]
                    self._writeback_line(set_idx, way)
        self.cycles += 4

    def golden_compare(self, words: int = 256) -> dict[str, Any]:
        mismatches: list[dict[str, Any]] = []
        for i in range(words):
            if self.slow[i] != self.golden[i]:
                mismatches.append({
                    "word": i,
                    "slow": f"0x{self.slow[i]:08x}",
                    "golden": f"0x{self.golden[i]:08x}",
                })
        checksum = 0
        for i in range(words):
            checksum = (checksum + self.golden[i] + (self.slow[i] << 1)) & _U32_MASK
        digest = hashlib.sha256(
            "|".join(f"{self.golden[i]:08x}" for i in range(words)).encode("ascii")
        ).hexdigest()[:16]
        return {
            "checked_words": words,
            "mismatches": len(mismatches),
            "mismatch_detail": mismatches[:8],
            "checksum": f"{checksum:08x}",
            "digest": digest,
            "pass": len(mismatches) == 0,
        }


def run_canonical_track(cfg: JobConfig) -> dict[str, Any]:
    """对一份已校验合法的作业执行 canonical 双路命中轨检与黄金主存对读。"""
    latency = int(cfg.values.get("mem_latency", "3"))
    tr = CanonicalTrack(mem_latency=latency)

    # 与 tb/tb_basic_rw.v 完全一致的操作序列（序号对应轨迹 CASE 序）。
    tr.read(0x000C, 0, 1)
    tr.read(0x000D, 1, 2)
    tr.read(0x000E, 1, 3)
    tr.read(0x000F, 1, 4)
    tr.read(0x004C, 0, 5)
    tr.read(0x000C, 1, 6)
    tr.read(0x004F, 1, 7)
    tr.write(0x000D, 0xDEADBEEF, 0b1111, 1, 8)
    tr.write(0x000D, 0x00112200, 0b0110, 1, 9)
    tr.read(0x000D, 1, 10)
    tr.write(0x0014, 0x55AA1234, 0b1101, 0, 11)
    tr.read(0x0014, 1, 12)
    tr.read(0x0017, 1, 13)
    tr.flush_all()
    golden = tr.golden_compare(256)

    summary = {
        "req": tr.req, "rd_hit": tr.rd_hit, "wr_hit": tr.wr_hit,
        "miss": tr.miss, "wb": tr.wb_lines, "maint": tr.maint,
        "conflict": tr.conflict, "errors": tr.errors,
        "cycles": tr.cycles,
    }
    track_pass = tr.errors == 0 and tr.conflict == 0 and golden["pass"]
    return {
        "dual_hits": tr.hits,
        "summary": summary,
        "golden": golden,
        "track_pass": track_pass,
        "tagged_log": render_job_log(cfg, tr, golden),
    }


def render_job_log(cfg: JobConfig, tr: CanonicalTrack, golden: dict[str, Any]) -> str:
    """渲染与 Verilog 日志同风格的带标签轨检文本（供落盘与独立脚本对照）。"""
    lines: list[str] = [
        f"JOB_BEGIN code={cfg.code} name={cfg.name} base_profile={cfg.values.get('base_profile', '')}",
    ]
    for h in tr.hits:
        kv = " ".join(f"{k}={v}" for k, v in h.items() if v != "")
        lines.append(f"DUAL_HIT {kv}")
    g = golden
    lines.append(
        f"GOLDEN_CHECK job={cfg.code} checked={g['checked_words']} "
        f"mismatches={g['mismatches']} checksum={g['checksum']} digest={g['digest']}"
    )
    s = {
        "req": tr.req, "rd_hit": tr.rd_hit, "wr_hit": tr.wr_hit, "miss": tr.miss,
        "wb": tr.wb_lines, "maint": tr.maint, "conflict": tr.conflict, "errors": tr.errors,
    }
    lines.append("JOB_SUMMARY " + " ".join(f"{k}={v}" for k, v in s.items()))
    if tr.errors == 0 and tr.conflict == 0 and g["pass"]:
        lines.append(f"JOB_TRACK_PASS {cfg.code}")
    else:
        lines.append(f"JOB_TRACK_FAIL {cfg.code} errors={tr.errors} golden_mismatch={g['mismatches']}")
    lines.append(f"JOB_END code={cfg.code}")
    return "\n".join(lines) + "\n"


def inspect_job(ref: str | Path, *, write_log: bool = True) -> dict[str, Any]:
    """单份微架构作业独立轨检：返回结构化结果（非法配置不执行轨迹）。"""
    cfg = parse_job_config(ref)
    result: dict[str, Any] = {
        "code": cfg.code,
        "name": cfg.name,
        "job_ref": str(cfg.path.relative_to(runner.ROOT)) if str(cfg.path).startswith(str(runner.ROOT)) else str(cfg.path),
        "config": dict(cfg.values),
        "config_valid": cfg.valid,
        "illegal_params": list(cfg.validation_errors),
        "standalone_qualified": False,
        "verdict": "INVALID_CONFIG",
        "dual_hits": [],
        "summary": {},
        "golden": None,
        "log_path": "",
    }
    if not cfg.valid:
        result["verdict"] = "INVALID_CONFIG"
        result["standalone_qualified"] = False
    else:
        track = run_canonical_track(cfg)
        result["dual_hits"] = track["dual_hits"]
        result["summary"] = track["summary"]
        result["golden"] = {k: v for k, v in track["golden"].items() if k != "mismatch_detail"}
        result["verdict"] = "PASS" if track["track_pass"] else "TRACK_FAIL"
        result["standalone_qualified"] = bool(track["track_pass"])
        if write_log:
            JOB_LOG_DIR.mkdir(parents=True, exist_ok=True)
            log_path = JOB_LOG_DIR / f"{cfg.code}.log"
            log_path.write_text(track["tagged_log"], encoding="utf-8")
            result["log_path"] = str(log_path.relative_to(runner.ROOT))
    return result


# ---------------------------------------------------------------------------
# 合装样本清单
# ---------------------------------------------------------------------------

def load_assembly(ref: str | Path) -> dict[str, Any]:
    p = Path(ref)
    if not p.is_absolute():
        candidate = BATCH_ASSEMBLIES_DIR / p
        if candidate.exists():
            p = candidate
        elif not p.suffix:
            candidate = BATCH_ASSEMBLIES_DIR / f"{p}.json"
            if candidate.exists():
                p = candidate
        if not p.exists():
            p = runner.ROOT / p
    data = json.loads(p.read_text(encoding="utf-8"))
    data["_path"] = str(p)
    return data


def list_assemblies() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if BATCH_ASSEMBLIES_DIR.exists():
        for p in sorted(BATCH_ASSEMBLIES_DIR.glob("*.json")):
            out.append(load_assembly(p))
    return out


def inspect_assembly_jobs(assembly: dict[str, Any]) -> list[dict[str, Any]]:
    """按装入名单槽位顺序逐份独立轨检（单份规矩不变）。"""
    results: list[dict[str, Any]] = []
    for slot in assembly.get("slots", []):
        job_ref = slot["job"]
        res = inspect_job(job_ref)
        res["slot"] = int(slot.get("slot", len(results)))
        res["manifest_role"] = slot.get("role", "")
        results.append(res)
    return results
