"""AI 错题·解题诊断器后端。

顺带把仓库根目录放进 `sys.path`，好让后端能 `import ai`（顶层 ai 包与
backend 平级）。放在包初始化里而不是各调用点，是为了避免不同入口
（uvicorn / pytest / 脚本）各写一份而漏掉其中一个。
"""

import sys
from pathlib import Path

# 交付版本号的唯一来源：`/openapi.json` 的 info.version 与 `/api/health` 的 version 都读它。
# 发版（打 tag）时只改这一处，别在各处硬编码——之前 FastAPI(version="0.1.0") 与 tag 漂了两个小版本（#97）。
__version__ = "0.2.2"

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))