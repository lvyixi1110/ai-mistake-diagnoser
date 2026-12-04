"""统一错误响应，结构见 docs/api-contract.md §3「错误响应」。"""

import json
import logging

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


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


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("未处理异常: %s %s", request.method, request.url.path)
    request_id = await _peek_request_id(request)
    return JSONResponse(
        status_code=500,
        content=error_body(
            request_id, "INTERNAL_ERROR", "服务内部异常，若可重试请稍后再试。", True
        ),
    )
