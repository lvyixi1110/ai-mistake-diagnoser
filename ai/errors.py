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
    # 与契约 §3 的错误响应示例逐字一致（此前实现里的自述是「模型调用超时」，
    # 和文档示例对不上；改成固定文案后两边只有一个来源）
    user_message = "诊断服务响应超时，请稍后重试。"


class LLMRateLimitError(AIError):
    """模型服务限流 → 429 RATE_LIMITED。

    可重试，但不要在客户端内部立刻重试：429 通常要等一个窗口，
    让前端按自己的节奏退避更有意义。
    """

    code = "RATE_LIMITED"
    retryable = True
    user_message = "模型服务限流，请稍后重试。"


class LLMFormatError(AIError):
    """模型返回不符合约定（不是 JSON、字段缺失、枚举越界）。

    异常自述里带的是**模型原始输出片段**（`ai/client.py` 的 `text[:120]`、
    `ai/schema.py` 的 `value!r`）——那里面可能是题目原文、学生答案，属于用户内容，
    不该出现在一个会被前端原样渲染的字段里。所以给固定文案，原文留给日志。
    """

    code = "LLM_ERROR"
    retryable = True
    user_message = "模型返回内容不符合约定，本次诊断未能完成，请重试。"


class LLMTruncatedError(LLMFormatError):
    """模型输出被 `max_tokens` 截断（`finish_reason=length`）。

    单独成类是为了让 `LLMClient` 能对它做一次**降级重试**，而不是像其它格式错误
    那样直接抛给用户：截断不是「模型坏了」，是「配额不够」，抬 `max_tokens` 并关掉
    思考链多半就好了（#99）。

    对外仍是 `LLM_FORMAT_ERROR` 语义（`code` 与 `user_message` 都沿用父类），
    契约与前端映射不需要改——重试后仍然截断才算这次诊断失败。
    """

    # 供重试分支判定，避免用 isinstance 之外的隐式约定；子类关系本身也够用
    truncated = True


class LLMError(AIError):
    """模型调用失败（连接失败、4xx/5xx、鉴权错误）。

    异常自述里可能带**上游原始报文**（`ai/client.py:122` 的 `response.text[:160]`），
    其中含网关错误、请求 id，极端情况下还会回显密钥片段。message 会被前端渲染，
    所以只给固定文案；原文由 `ai_exception_handler` 的 warning 日志承接。
    """

    code = "LLM_ERROR"
    retryable = True
    user_message = "模型服务暂时不可用，请稍后重试。"


class LLMConfigError(AIError):
    """配置缺失（没填 base_url / model）——重试没有意义。

    **有意不给 `user_message`**：这条自述里是「该填哪个环境变量」的提示
    （`services/diagnosis.py:126`），是部署者唯一的排障线索；其中唯一的 URL 是
    公共示例端点 `https://api.openai.com/v1`，不属于路径 / 密钥 / 上游报文。
    涉及这句取舍的讨论见 #69。
    """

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
