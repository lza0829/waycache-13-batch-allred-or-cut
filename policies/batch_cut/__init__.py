"""只剔坏份规则包（batch_cut）。"""

from __future__ import annotations

RULE_ID = "batch_cut"


def adjudicate(job_results: list[dict]) -> list[str]:
    """只剔坏份裁决：按装入顺序保留所有单份合格作业名，剔除不合格者。"""
    from harness.batch_rules import adjudicate as _adjudicate

    return _adjudicate(job_results, RULE_ID)


__all__ = ["RULE_ID", "adjudicate"]
