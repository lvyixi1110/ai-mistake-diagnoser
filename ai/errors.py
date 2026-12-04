"""AI 链路异常。

每个异常对应 docs/api-contract.md §3 里的一个错误码，后端只做
「异常 → HTTP 状态码」的映射，不再自己猜原因。
"""


class AIError(RuntimeError):
    """AI 链路异常基类。"""

    code = "LLM_ERROR"
    retryable = True
    # 是否值得在客户端内部立刻重试一次（网络抖动、5xx）
    transient = False


class LLMTimeoutError(AIError):
    """模型调用超时 → 504 LLM_TIMEOUT。

    刻意**不在客户端内部重试**（transient=False）：一次超时已经等满 30s，
    立刻再等 30s 只是把用户从「35 秒没反应」变成「65 秒没反应」，而多半还是同一个
    超时。一次诊断最多两次调用（verdict + steps），两次都重试的话最坏 120s，
    远超契约承诺的 30s。真要重试交给前端（504 是 retryable=true），由用户决定。
    """

    code = "LLM_TIMEOUT"
    retryable = True
    transient = False


class LLMRateLimitError(AIError):
    """模型服务限流 → 429 RATE_LIMITED。

    可重试，但不要在客户端内部立刻重试：429 通常要等一个窗口，
    让前端按自己的节奏退避更有意义。
    """

    code = "RATE_LIMITED"
    retryable = True


class LLMFormatError(AIError):
    """模型返回不符合约定（不是 JSON、字段缺失、枚举越界）。"""

    code = "LLM_ERROR"
    retryable = True


class LLMError(AIError):
    """模型调用失败（连接失败、4xx/5xx、鉴权错误）。"""

    code = "LLM_ERROR"
    retryable = True


class LLMConfigError(AIError):
    """配置缺失（没填 base_url / model）——重试没有意义。"""

    code = "INTERNAL_ERROR"
    retryable = False


class RAGUnavailableError(AIError):
    """题库不可用 → 503 RAG_UNAVAILABLE，可降级为「无相似题」。"""

    code = "RAG_UNAVAILABLE"
    retryable = True