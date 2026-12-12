"""只剔坏份规则的可导入钩子：``adjudicate(job_results) -> 合格作业名列表``。

与 ``policies/batch_cut/policy.json`` 声明及 ``harness.batch_rules``
canonical 引擎保持同一语义，供外部验证脚本 / 评测器直接导入复核。
"""

from __future__ import annotations

from . import RULE_ID, adjudicate

__all__ = ["RULE_ID", "adjudicate"]
