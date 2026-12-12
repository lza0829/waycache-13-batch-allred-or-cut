"""合装样本在两套裁定规则下的权威预期台账（脚本一自检与总验收共用）。

预期以作业代码（code）表达，顺序即装入名单中合格作业的保留顺序。
这张表是任务口径的固化：同一“两合法掺一非法”样本在 allred/cut 下必须
交出相反台账；坏份排位不得影响 cut 结果。
"""

from __future__ import annotations

from typing import Dict, List

ALPHA = "job_alpha"
BETA = "job_beta"
GAMMA = "job_gamma"
BAD_WAYS = "job_bad_ways"
BAD_TIMING = "job_bad_timing"
BAD_REPL = "job_bad_repl"

# assembly_id -> {rule_id: 期望裁决后的 qualified_codes}
EXPECTED_QUALIFIED_CODES: Dict[str, Dict[str, List[str]]] = {
    "single_legal_alpha": {
        "batch_allred": [ALPHA],   # 纯单份合法对照：无坏份触发连坐，原规矩不变
        "batch_cut": [ALPHA],
    },
    "mix_2ok_1bad_head": {
        "batch_allred": [],
        "batch_cut": [ALPHA, BETA],  # 坏份居首
    },
    "mix_2ok_1bad_mid": {
        "batch_allred": [],
        "batch_cut": [ALPHA, BETA],  # 坏份居中
    },
    "mix_2ok_1bad_tail": {
        "batch_allred": [],
        "batch_cut": [ALPHA, BETA],  # 坏份居尾
    },
    "mix_1ok_2bad_legal_tail": {
        "batch_allred": [],
        "batch_cut": [GAMMA],       # 唯一合法伽马在尾部
    },
    "mix_1ok_2bad_legal_mid": {
        "batch_allred": [],
        "batch_cut": [GAMMA],       # 唯一合法伽马居中
    },
    "mix_1ok_2bad_legal_head": {
        "batch_allred": [],
        "batch_cut": [GAMMA],       # 唯一合法伽马居首
    },
}

# 每个合装样本中应被识别出的坏份代码（用于校验校验器本身没有漏判/误判）。
EXPECTED_BAD_CODES: Dict[str, List[str]] = {
    "single_legal_alpha": [],
    "mix_2ok_1bad_head": [BAD_WAYS],
    "mix_2ok_1bad_mid": [BAD_WAYS],
    "mix_2ok_1bad_tail": [BAD_WAYS],
    "mix_1ok_2bad_legal_tail": [BAD_WAYS, BAD_TIMING],
    "mix_1ok_2bad_legal_mid": [BAD_WAYS, BAD_TIMING],
    "mix_1ok_2bad_legal_head": [BAD_REPL, BAD_TIMING],
}

REQUIRED_COMBINED_SAMPLES = [
    "mix_2ok_1bad_head",
    "mix_2ok_1bad_mid",
    "mix_2ok_1bad_tail",
    "mix_1ok_2bad_legal_tail",
    "mix_1ok_2bad_legal_mid",
    "mix_1ok_2bad_legal_head",
]
SINGLE_CONTROL = "single_legal_alpha"
MIN_TOTAL_SETS = 4
