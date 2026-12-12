"""连坐清空规则包（batch_allred）。"""

from __future__ import annotations

RULE_ID = "batch_allred"


def adjudicate(job_results: list[dict]) -> list[str]:
    """连坐清空裁决：任一作业非单份合格则返回空名集合，否则按装入顺序返回全部合格名。"""
    from harness.batch_rules import adjudicate as _adjudicate

    return _adjudicate(job_results, RULE_ID)


__all__ = ["RULE_ID", "adjudicate"]
