"""OpenAI 兼容的 Chat Completions 客户端。

为什么不用各家官方 SDK：服务商还没定（#10），而 OpenAI 兼容协议已经覆盖
豆包 / DeepSeek / 通义 / vLLM 等，换 `LLM_BASE_URL` 即可，不必换依赖。

约定（对应契约 §2、§3）：
- 只返回 JSON 对象，解析失败抛 LLMFormatError；
- 超时抛 LLMTimeoutError，由后端映射成 504；
- 429 抛 LLMRateLimitError，映射成 429；
- 连接失败或 5xx 允许内部重试一次，其余一律直接抛出。
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

import httpx

from .errors import LLMError, LLMFormatError, LLMRateLimitError, LLMTimeoutError

logger = logging.getLogger(__name__)

_FENCE = re.compile(r"```(?:json)?\s*(.+?)```", re.S)
_OBJECT = re.compile(r"\{.*\}", re.S)
_MAX_ATTEMPTS = 2
_BACKOFF_SECONDS = 0.6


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
        self._http = http
        self.last_usage: dict[str, Any] = {}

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
        for attempt in range(_MAX_ATTEMPTS):
            try:
                return self._read_json(self._post(url, headers, payload))
            except LLMError as exc:
                if not exc.transient or attempt == _MAX_ATTEMPTS - 1:
                    raise
                logger.warning("模型调用失败，%.1fs 后重试一次：%s", _BACKOFF_SECONDS, exc)
                last_error = exc
                time.sleep(_BACKOFF_SECONDS)
        raise last_error or LLMError("模型调用失败")

    # ---------- 内部 ----------

    def _post(self, url: str, headers: dict[str, str], payload: dict[str, Any]) -> httpx.Response:
        try:
            if self._http is not None:
                return self._http.post(url, headers=headers, json=payload, timeout=self.timeout)
            with httpx.Client(timeout=self.timeout) as client:
                return client.post(url, headers=headers, json=payload)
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
            raise LLMFormatError(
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
