"""连坐清空规则的可导入钩子：``adjudicate(job_results) -> 合格作业名列表``。

该文件是 ``policies/batch_allred/policy.json`` 声明规则的代码锚点，
与 ``harness.batch_rules``  canonical 引擎共用同一裁决实现，
供外部验证脚本 / 评测器直接导入复核，避免规则只存在于 shell 文本里。
"""

from __future__ import annotations

from . import RULE_ID, adjudicate

__all__ = ["RULE_ID", "adjudicate"]
