"""OpenAI 兼容的 Chat Completions 客户端。

为什么不用各家官方 SDK：服务商还没定（#10），而 OpenAI 兼容协议已经覆盖
豆包 / DeepSeek / 通义 / vLLM 等，换 `LLM_BASE_URL` 即可，不必换依赖。

约定（对应契约 §2、§3）：
- 只返回 JSON 对象，解析失败抛 LLMFormatError；
- 超时抛 LLMTimeoutError，由后端映射成 504；
- 429 抛 LLMRateLimitError，映射成 429；
- 连接失败或 5xx 允许内部重试一次，其余一律直接抛出；
- 输出被 max_tokens 截断（finish_reason=length）时抛 LLMTruncatedError，
  并**降级重试一次**（抬 max_tokens，端点认 thinking 时再顺手关掉思考链）
  ——它是最典型的可自愈失败（#99）。

连接复用（#99）：实例自持一个长生命周期 `httpx.Client`。一次诊断是两次串行调用，
共用同一连接即只付一次 TCP + TLS 握手；跨境端点单次握手常在 100–300ms，
而这段时间正好是用户盯着转圈的时间。用 `close()` 或 `with` 释放连接池。
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

import httpx

from .errors import (
    LLMError,
    LLMFormatError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMTruncatedError,
)

logger = logging.getLogger(__name__)

_FENCE = re.compile(r"```(?:json)?\s*(.+?)```", re.S)
_OBJECT = re.compile(r"\{.*\}", re.S)
_MAX_ATTEMPTS = 2
_BACKOFF_SECONDS = 0.6
# 截断重试时把 max_tokens 抬到原来的 1.5 倍。抬太多会让「本来就慢」的题更慢，
# 抬太少则大概率再截一次；1.5 倍是 1400 → 2100 这个量级。
_TRUNCATION_BOOST = 1.5
# 连接超时单独设：连不上要快错（跨境网络抖动时 30s 的 read 超时毫无意义），
# 读得慢才是模型在生成。取 min 是为了不把整体超时改大。
_CONNECT_TIMEOUT = 5.0


class LLMClient:
    """最小可用的模型客户端：一次调用拿一个 JSON 对象。"""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 30.0,
        temperature: float = 0.0,
        json_mode: bool = True,
        thinking_disabled: bool = False,
        http: httpx.Client | None = None,
    ) -> None:
        if not base_url.strip():
            raise ValueError("base_url 不能为空")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.temperature = temperature
        # 部分兼容实现不认 response_format，可在 .env 里关掉，改由提示词约束 JSON
        self.json_mode = json_mode
        # reasoning 模型默认会先输出思考链再输出 JSON，思考链常达 1000+ token，
        # 会把 max_tokens 配额吃光导致 JSON 截断。是否关闭思考链由调用方决定：
        # 默认 False（不注入 thinking 参数，保持端点兼容），用 reasoning 模型时
        # 可在 .env 里设 LLM_THINKING_DISABLED=true 打开。
        self.thinking_disabled = thinking_disabled
        # 连接池归实例所有。测试注入 http 时完全尊重注入对象（MockTransport 走它），
        # 那种情况下生命周期由调用方负责，close() 不去碰。
        self._owns_http = http is None
        self._http = http if http is not None else httpx.Client(
            timeout=httpx.Timeout(timeout, connect=min(_CONNECT_TIMEOUT, timeout)),
            limits=httpx.Limits(max_connections=8, max_keepalive_connections=8),
        )
        self.last_usage: dict[str, Any] = {}

    def close(self) -> None:
        """关闭自建连接池；注入的 http 不动（谁建谁关）。"""
        if self._owns_http and not self._http.is_closed:
            self._http.close()

    def __enter__(self) -> "LLMClient":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def complete_json(self, *, system: str, user: str, max_tokens: int = 1400) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.temperature,
            "max_tokens": max_tokens,
        }
        if self.json_mode:
            payload["response_format"] = {"type": "json_object"}
        # DeepSeek 等 reasoning 模型：显式关掉思考链，把全部配额留给 JSON 输出。
        if self.thinking_disabled:
            payload["thinking"] = {"type": "disabled"}

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        url = f"{self.base_url}/chat/completions"

        last_error: LLMError | None = None
        attempts = 0
        transient_retried = False
        truncation_retried = False
        # 两种重试（瞬态 / 截断）各自最多一次，合计不超过 _MAX_ATTEMPTS + 1 次请求，
        # 免得「截断后再撞 5xx」这种组合把耗时堆到用户不可接受。
        max_requests = _MAX_ATTEMPTS + 1
        while attempts < max_requests:
            attempts += 1
            try:
                return self._read_json(self._post(url, headers, payload))
            except LLMTruncatedError as exc:
                # 截断是可自愈的：抬配额 + 关思考链再来一次（#99）
                if truncation_retried:
                    raise
                truncation_retried = True
                boosted = int(payload["max_tokens"] * _TRUNCATION_BOOST)
                # 只在端点本来就认 thinking 参数时注入（#111）：无条件写会让 OpenAI
                # 官方等端点对未知参数硬 400，把「可能自愈」变成「必定失败」，
                # 还顺手把真正的错误原因（配额不够）盖掉。
                logger.warning(
                    "模型输出被截断（finish_reason=length），max_tokens %d → %d%s后重试一次：%s",
                    payload["max_tokens"],
                    boosted,
                    "、关闭思考链" if self.thinking_disabled else "",
                    exc,
                )
                payload["max_tokens"] = boosted
                if self.thinking_disabled:
                    payload["thinking"] = {"type": "disabled"}
                continue
            except LLMError as exc:
                if not exc.transient or transient_retried:
                    raise
                transient_retried = True
                logger.warning("模型调用失败，%.1fs 后重试一次：%s", _BACKOFF_SECONDS, exc)
                last_error = exc
                time.sleep(_BACKOFF_SECONDS)
        raise last_error or LLMError("模型调用失败")

    # ---------- 内部 ----------

    def _post(self, url: str, headers: dict[str, str], payload: dict[str, Any]) -> httpx.Response:
        try:
            return self._http.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError("模型调用超时，请稍后重试。") from exc
        except httpx.HTTPError as exc:
            err = LLMError("无法连接模型服务，请检查网络或 LLM_BASE_URL。")
            err.transient = True
            raise err from exc

    def _read_json(self, response: httpx.Response) -> dict[str, Any]:
        if response.status_code == 429:
            raise LLMRateLimitError("模型服务限流，请稍后重试。")
        if response.status_code >= 500:
            err = LLMError(f"模型服务异常（HTTP {response.status_code}），请稍后重试。")
            err.transient = True
            raise err
        if response.status_code >= 400:
            raise LLMError(
                f"模型调用失败（HTTP {response.status_code}）：{response.text[:160]}"
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise LLMFormatError("模型返回的不是 JSON 响应体。") from exc

        self.last_usage = data.get("usage") or {}
        choices = data.get("choices") or []
        choice = choices[0] if choices else {}
        # 输出被 max_tokens 截断时，模型会给 finish_reason="length" 而不是正常结束。
        # 不读它的话，截断的 JSON 会在 _loads 里报「不是合法 JSON」，看日志的人会去
        # 查提示词/模型/JSON 模式，而真因是配额不够。这里把真因点出来。
        if choice.get("finish_reason") == "length":
            raise LLMTruncatedError(
                "模型输出被 max_tokens 截断（finish_reason=length）："
                "请调大 max_tokens，或对 reasoning 模型开启 LLM_THINKING_DISABLED 关闭思考链。"
            )
        content = (choice.get("message") or {}).get("content") or ""
        if isinstance(content, list):  # 少数实现把 content 拆成多段
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        return _loads(str(content))


def _loads(content: str) -> dict[str, Any]:
    """从模型输出里取出 JSON 对象，容忍 ```json 围栏与前后废话。"""
    text = content.strip()
    if not text:
        raise LLMFormatError("模型返回内容为空。")

    fenced = _FENCE.search(text)
    if fenced:
        text = fenced.group(1).strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        matched = _OBJECT.search(text)
        if not matched:
            raise LLMFormatError(f"模型返回不是 JSON：{text[:120]}") from None
        try:
            data = json.loads(matched.group(0))
        except json.JSONDecodeError as exc:
            raise LLMFormatError(f"模型返回不是合法 JSON：{text[:120]}") from exc

    if not isinstance(data, dict):
        raise LLMFormatError("模型返回的 JSON 不是对象。")
    return data
