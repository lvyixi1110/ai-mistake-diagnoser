"""AI 错题·解题诊断器后端。

顺带把仓库根目录放进 `sys.path`，好让后端能 `import ai`（顶层 ai 包与
backend 平级）。放在包初始化里而不是各调用点，是为了避免不同入口
（uvicorn / pytest / 脚本）各写一份而漏掉其中一个。
"""

import sys
from pathlib import Path

# 交付版本号的**唯一来源**：`/openapi.json` 的 `info.version` 与 `/api/health` 的
# `version` 都读它。此前 main.py 里硬编码 "0.1.0"，仓库发到 v0.2.1 时 /docs 还写着
# 0.1.0——外部能看到的两处版本号对不上（#97）。
#
# 发版时**只改这一行**，改完与 tag 对齐。
__version__ = "0.2.2"

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))