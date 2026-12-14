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
    # 面向用户的固定文案。None 表示沿用异常自身的说明（即 str(exc)）。
    # 凡是 str(exc) 里可能带绝对路径、上游原始报文、密钥片段这类内部细节，
    # 都必须在这里给一句干净的话——message 会被前端原样渲染到页面上。
    user_message: str | None = None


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
    """题库不可用 → 503 RAG_UNAVAILABLE，**本次诊断整单失败**，不降级。

    口径见契约 §3：题库文件缺失 / 非法 JSON / 结构不是题目数组，都属于
    部署或版本问题，不是「这次没召回」；返回半成品（200 + 空相似题）会让
    「检索挂了」看起来像「题目就是没匹配上」，反而更难排查。
    二期若要做降级，需要新增 `meta.rag_degraded` 并联动前端文案，
    不是改这一处就行。

    `user_message` 必须给固定文案：异常自带的说明里带的是**绝对路径**
    （解析到仓库内的 `ai/rag/questions.json`），而 message 会被前端原样渲染。
    """

    code = "RAG_UNAVAILABLE"
    # 题库文件缺失是部署/配置问题，用户点重试还是 503，标成可重试只会白耗一次点击。
    retryable = False
    user_message = "题库暂时不可用，本次诊断无法完成。请联系管理员检查题库文件。"
