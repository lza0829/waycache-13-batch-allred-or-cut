"""成批轨检裁定策略包。

两套规则与 ``configs/batch_assemblies`` 合装样本配套：

- :mod:`policies.batch_allred` —— 连坐清空：合装名单中任一作业不合格，
  整批合格作业名集合退为空集，黄金主存过关名册同步为空。
- :mod:`policies.batch_cut` —— 只剔坏份：仅剔除非法/不合格作业名，
  其余自身单份轨检合格的作业名按装入顺序保留，黄金名册逐份吻合。

运行时当前规则由 ``policies/active_rule`` 与
``data/runs/batch_state/active_rule`` 持久化，冷启动新进程读取同一裁定。
"""

from __future__ import annotations

RULE_ALLRED = "batch_allred"
RULE_CUT = "batch_cut"
RULE_IDS = (RULE_ALLRED, RULE_CUT)

RULE_LABELS = {
    RULE_ALLRED: "连坐清空",
    RULE_CUT: "只剔坏份",
}

__all__ = ["RULE_ALLRED", "RULE_CUT", "RULE_IDS", "RULE_LABELS"]
