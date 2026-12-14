"""统一错误响应，结构见 docs/api-contract.md §3「错误响应」。"""

import json
import logging

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from ai.errors import AIError

logger = logging.getLogger(__name__)


class PipelineNotReadyError(RuntimeError):
    """已配置模型密钥，但真实诊断链路还没接入。

    这种情况下必须明确失败：宁可返回 501，也不能把契约示例数据当成
    真实诊断结果返回——那会让「有没有配 Key」看起来像「链路有没有通」。
    """


def error_body(request_id: str, code: str, message: str, retryable: bool) -> dict:
    return {
        "request_id": request_id,
        "error": {"code": code, "message": message, "retryable": retryable},
    }


async def _peek_request_id(request: Request) -> str:
    """尽力从原始请求体里取 request_id，取不到就用 unknown。

    校验失败时 Pydantic 拿不到完整模型，但错误响应仍应带上追踪 ID。
    """
    try:
        raw = await request.body()
        payload = json.loads(raw)
        return str(payload.get("request_id") or "unknown")
    except Exception:
        return "unknown"


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    request_id = await _peek_request_id(request)
    errors = exc.errors() if callable(exc.errors) else []
    too_long = [e for e in errors if "too_long" in str(e.get("type", ""))]
    if too_long:
        field = ".".join(str(p) for p in too_long[0].get("loc", [])[1:]) or "字段"
        return JSONResponse(
            status_code=400,
            content=error_body(
                request_id,
                "TEXT_TOO_LONG",
                f"{field} 长度超出上限，请精简后重试。",
                False,
            ),
        )

    detail = "；".join(
        "%s: %s" % (".".join(str(p) for p in e.get("loc", [])[1:]) or "body", e.get("msg", ""))
        for e in errors[:5]
    ) or "请求字段不合法。"
    return JSONResponse(
        status_code=400,
        content=error_body(request_id, "INVALID_REQUEST", detail, False),
    )


async def pipeline_not_ready_handler(
    request: Request, exc: PipelineNotReadyError
) -> JSONResponse:
    """501：配了密钥但链路没接。前端应按「不可重试」处理，别让用户反复点。"""
    logger.warning("诊断链路未接入，已拒绝请求: %s %s", request.method, request.url.path)
    request_id = await _peek_request_id(request)
    return JSONResponse(
        status_code=501,
        content=error_body(
            request_id,
            "PIPELINE_NOT_READY",
            "服务已配置模型密钥，但真实诊断链路尚未接入；请改用假数据模式联调。",
            False,
        ),
    )


async def ai_exception_handler(request: Request, exc: AIError) -> JSONResponse:
    """把 AI 链路异常映射成契约 §3 的错误码。

    映射规则写在异常类上（`ai/errors.py`），这里只翻成 HTTP 状态码，
    避免「到底算 500 还是 504」这类判断散落在业务代码里。
    """
    status_by_code = {
        "LLM_TIMEOUT": 504,
        "RATE_LIMITED": 429,
        "RAG_UNAVAILABLE": 503,
    }
    status_code = status_by_code.get(exc.code, 500)
    # 详细原因只进日志：它可能带题库绝对路径、上游原始报文这类内部细节，
    # 而 message 会被前端原样渲染（InputView 的 {{ error.message }}）。
    logger.warning(
        "AI 链路异常 %s（%s）: %s %s | 详情: %s",
        exc.code,
        status_code,
        request.method,
        request.url.path,
        exc,
    )
    request_id = await _peek_request_id(request)
    message = getattr(exc, "user_message", None) or str(exc) or "模型调用失败，请稍后重试。"
    return JSONResponse(
        status_code=status_code,
        content=error_body(
            request_id,
            exc.code,
            message,
            exc.retryable,
        ),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("未处理异常: %s %s", request.method, request.url.path)
    request_id = await _peek_request_id(request)
    return JSONResponse(
        status_code=500,
        content=error_body(
            request_id, "INTERNAL_ERROR", "服务内部异常，若可重试请稍后再试。", True
        ),
    )


async def http_exception_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    """把 /api 命名空间下「未命中业务路由」的 404/405 统一成契约形状。

    SPA fallback 只注册了 GET，`POST /api/foo` 这类请求命不中任何业务路由、
    也不进 fallback，会落到 Starlette 默认的 `{"detail": "Not Found"}`——
    与 GET /api/foo 返回的 `error_body` 形状不一致。这里对 /api 前缀的
    404/405 统一成 `error_body`：404 用 `NOT_FOUND`，405 用独立的
    `METHOD_NOT_ALLOWED`（不能顶着 NOT_FOUND，否则前端按 code 分支时会把
    「方法不对」误渲染成「记录不存在」）。非 /api 路径（如静态资源、SPA
    子路由）不受影响，仍走框架默认行为。
    """
    if request.url.path == "/api" or request.url.path.startswith("/api/"):
        if exc.status_code in (404, 405):
            request_id = await _peek_request_id(request)
            return JSONResponse(
                status_code=exc.status_code,
                content=error_body(
                    request_id,
                    "METHOD_NOT_ALLOWED" if exc.status_code == 405 else "NOT_FOUND",
                    "方法不允许。" if exc.status_code == 405 else "接口不存在。",
                    False,
                ),
                headers=dict(exc.headers or {}),
            )
    # 非 /api 路径：转回默认处理器，保留 headers（405 的 Allow、401 的 WWW-Authenticate 等）
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers=dict(exc.headers or {}),
    )
