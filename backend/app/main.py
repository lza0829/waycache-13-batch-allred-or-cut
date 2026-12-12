"""路存观测服务接口：只输出结构化展示字段，确保页面无原始文本甩屏。"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from harness import views

app = FastAPI(title="路存 · 二路组相联片上缓存观测服务", version="1.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_PASSTHROUGH_KEYS = (
    "query_addr",
    "table",
    "secondary_table",
    "wave_tracks",
    "bypass_name_set",
    "bypass_signature",
    "bypass_source_session",
)


def _sanitize(payload: dict[str, Any]) -> dict[str, Any]:
    clean_highlights = []
    for item in payload.get("highlights") or []:
        if isinstance(item, str):
            text = item.strip()
            if text and not text.startswith("{") and not text.startswith("["):
                clean_highlights.append(text)
    out: dict[str, Any] = {
        "title": str(payload.get("title") or ""),
        "subtitle": str(payload.get("subtitle") or ""),
        "status": str(payload.get("status") or "ready"),
        "metrics": list(payload.get("metrics") or []),
        "highlights": clean_highlights,
    }
    for key in _PASSTHROUGH_KEYS:
        if payload.get(key) is not None:
            out[key] = payload[key]
    return out


class RuleSwitchBody(BaseModel):
    rule: str


class LedgerBody(BaseModel):
    assembly: str | None = None
    rule: str | None = None


@app.get("/api/health")
def health():
    return {"status": "pass", "service": "waycache", "ready": True}


@app.get("/api/overview")
def api_overview():
    return _sanitize(views.overview_view())


@app.get("/api/decode")
def api_decode(addr: str = Query(default="0x000D")):
    return _sanitize(views.decode_view(addr))


@app.get("/api/lookup")
def api_lookup_get():
    return _sanitize(views.lookup_view(force_run=False))


@app.post("/api/lookup")
def api_lookup_run():
    return _sanitize(views.lookup_view(force_run=True))


@app.get("/api/evict")
def api_evict_get():
    return _sanitize(views.evict_view(force_run=False))


@app.post("/api/evict")
def api_evict_run():
    return _sanitize(views.evict_view(force_run=True))


@app.get("/api/refill")
def api_refill_get():
    return _sanitize(views.refill_view(force_run=False))


@app.post("/api/refill")
def api_refill_run():
    return _sanitize(views.refill_view(force_run=True))


@app.get("/api/maint")
def api_maint_get():
    return _sanitize(views.maint_view(force_run=False))


@app.post("/api/maint")
def api_maint_run():
    return _sanitize(views.maint_view(force_run=True))


@app.get("/api/watchdog")
def api_watchdog_get():
    return _sanitize(views.watchdog_view(force_run=False))


@app.post("/api/watchdog")
def api_watchdog_run():
    return _sanitize(views.watchdog_view(force_run=True))


@app.get("/api/dual")
def api_dual_get():
    return _sanitize(views.dual_view(force_run=False))


@app.post("/api/dual")
def api_dual_run():
    return _sanitize(views.dual_view(force_run=True))


@app.get("/api/batch")
def api_batch_get():
    return _sanitize(views.batch_view(force_run=False))


@app.post("/api/batch")
def api_batch_run():
    return _sanitize(views.batch_view(force_run=True))


@app.get("/api/waves")
def api_waves_get():
    return _sanitize(views.waves_view(force_run=False))


@app.post("/api/waves")
def api_waves_run():
    return _sanitize(views.waves_view(force_run=True))


@app.get("/api/synth")
def api_synth_get():
    return _sanitize(views.synth_view(force_run=False))


@app.post("/api/synth")
def api_synth_run():
    return _sanitize(views.synth_view(force_run=True))


@app.get("/api/verdict")
def api_verdict_get():
    return _sanitize(views.verdict_view(force_run=False))


@app.post("/api/verdict")
def api_verdict_run():
    return _sanitize(views.verdict_view(force_run=True))


# ---------------------------------------------------------------------------
# 成批轨检：三份微架构配置作业合装的规则裁决（连坐清空 / 只剔坏份）
# ---------------------------------------------------------------------------

@app.get("/api/batch/policies")
def api_batch_policies():
    return views.batch_policies_view()


@app.post("/api/batch/rule")
def api_batch_rule_switch(body: RuleSwitchBody):
    try:
        return views.batch_switch_rule_view(body.rule)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


@app.get("/api/batch/assemblies")
def api_batch_assemblies():
    return views.batch_assemblies_view()


@app.get("/api/batch/ledger")
def api_batch_ledger(
    assembly: str = Query(default="mix_2ok_1bad_mid"),
    rule: str | None = Query(default=None),
):
    try:
        return views.batch_ledger_view(assembly_id=assembly, rule=rule)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


@app.post("/api/batch/ledger")
def api_batch_ledger_run(body: LedgerBody):
    try:
        return views.batch_ledger_view(assembly_id=body.assembly, rule=body.rule)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


@app.get("/api/batch/matrix")
def api_batch_matrix(rule: str | None = Query(default=None)):
    try:
        return views.batch_matrix_view(rule=rule)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


@app.get("/api/batch/acceptance")
def api_batch_acceptance():
    return views.batch_acceptance_view()


# ---------------------------------------------------------------------------
# 邻核独立会话 / 双核隔墙旁路名集合并发取样
# ---------------------------------------------------------------------------

@app.get("/api/neighbor/bypass")
def api_neighbor_bypass():
    return views.neighbor_bypass_view()


@app.get("/api/neighbor/sample")
def api_neighbor_sample(rounds: int = Query(default=120, ge=1, le=500),
                       threads: int = Query(default=2, ge=1, le=4)):
    return views.neighbor_sample_view(rounds=rounds, threads=threads)


@app.get("/api/neighbor/report")
def api_neighbor_report():
    return views.neighbor_report_view()
