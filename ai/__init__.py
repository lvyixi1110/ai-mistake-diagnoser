"""AI 侧代码：CoT 提示词、诊断链路、RAG 检索。

与后端的分工：
- 这里只产出「结构化诊断结果」，不碰 HTTP、不碰数据库；
- `backend/app/services/diagnosis.py` 负责映射成契约响应、把异常映射成错误码。

好处是评测脚本（#18）可以脱离 Web 服务直接 import 这个包跑批量样本。
"""

from .client import LLMClient
from .errors import (
    AIError,
    LLMConfigError,
    LLMError,
    LLMFormatError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMTruncatedError,
    RAGUnavailableError,
)
from .pipeline import Diagnosis, run

__all__ = [
    "AIError",
    "Diagnosis",
    "LLMClient",
    "LLMConfigError",
    "LLMError",
    "LLMFormatError",
    "LLMRateLimitError",
    "LLMTimeoutError",
    "LLMTruncatedError",
    "RAGUnavailableError",
    "run",
]