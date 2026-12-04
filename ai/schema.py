"""把模型输出收敛成契约形状。

模型永远可能「大致对」：多一个字段、少一个字段、枚举写成中文、steps 里漏掉
首个出错步骤。这些都不能直接透给前端，统一在这里校验/修正；
修不了就抛 LLMFormatError，让上层按 500 LLM_ERROR 重试。
"""

from __future__ import annotations

from typing import Any

from .errors import LLMFormatError

ERROR_TYPES = (
    "concept_confusion",
    "formula_misuse",
    "logic_gap",
    "calculation_slip",
    "misreading",
)
STEP_STATUS = ("ok", "error", "uncertain")
MAX_STEPS = 12
MAX_KNOWLEDGE_POINTS = 3
SUMMARY_LIMIT = 120


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def _confidence(value: Any, default: float = 0.5) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return min(1.0, max(0.0, round(number, 3)))


_TRUE_WORDS = {"true", "yes", "y", "1", "correct", "对", "是"}
_FALSE_WORDS = {"false", "no", "n", "0", "incorrect", "错", "否"}


def _as_bool(value: Any, *, field: str) -> bool:
    """严格解析布尔值。

    不能直接 bool()：`bool("false")` 是 True。`LLM_JSON_MODE=false` 时（部分兼容端点
    不认 response_format），模型很容易把布尔写成字符串 "false"，那样「判错」会被当成
    「判对」，而且不会报错——normalize_verdict 会走全对分支把 error_step_no 抹成 None，
    响应自洽得像真判对了一样，是最难查的一类静默错误。认不出来就抛错，不猜。
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in _TRUE_WORDS:
            return True
        if text in _FALSE_WORDS:
            return False
    raise LLMFormatError(f"verdict.{field} 不是布尔值：{value!r}")


def normalize_verdict(raw: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise LLMFormatError("verdict 不是 JSON 对象。")

    is_correct = _as_bool(raw.get("is_correct"), field="is_correct")
    summary = _text(raw.get("summary"))
    if not summary:
        raise LLMFormatError("verdict.summary 不能为空。")
    if len(summary) > SUMMARY_LIMIT:
        summary = summary[: SUMMARY_LIMIT - 1] + "…"

    if is_correct:
        return {
            "is_correct": True,
            "error_step_no": None,
            "error_type": None,
            "secondary_types": [],
            "summary": summary,
        }

    error_type = _text(raw.get("error_type"))
    if error_type not in ERROR_TYPES:
        raise LLMFormatError(f"未知错因：{error_type or '空'}")

    step_no = raw.get("error_step_no")
    if isinstance(step_no, bool) or not isinstance(step_no, int) or step_no < 1:
        raise LLMFormatError("判错时必须给出 error_step_no（≥1 的整数）。")

    secondary = []
    for item in raw.get("secondary_types") or []:
        code = _text(item)
        if code in ERROR_TYPES and code != error_type and code not in secondary:
            secondary.append(code)

    return {
        "is_correct": False,
        "error_step_no": step_no,
        "error_type": error_type,
        "secondary_types": secondary,
        "summary": summary,
    }


def normalize_steps(raw_steps: Any, *, error_step_no: int) -> list[dict[str, Any]]:
    if not isinstance(raw_steps, list) or not raw_steps:
        raise LLMFormatError("steps 为空：契约要求至少包含首个出错步骤。")

    steps: list[dict[str, Any]] = []
    seen: set[int] = set()
    for index, item in enumerate(raw_steps[:MAX_STEPS]):
        if not isinstance(item, dict):
            continue
        step_no = item.get("step_no")
        if isinstance(step_no, bool) or not isinstance(step_no, int) or step_no < 1:
            step_no = index + 1
        if step_no in seen:
            continue
        seen.add(step_no)

        status = _text(item.get("status"))
        if status not in STEP_STATUS:
            status = "uncertain"

        steps.append(
            {
                "step_no": step_no,
                "student_step": _text(item.get("student_step")),
                "correct_step": _text(item.get("correct_step")),
                "status": status,
                "difference": _text(item.get("difference")) or None,
                "comment": _text(item.get("comment")) or None,
            }
        )

    steps.sort(key=lambda step: step["step_no"])
    target = next((s for s in steps if s["step_no"] == error_step_no), None)
    if target is None:
        raise LLMFormatError(f"steps 未覆盖首个出错步骤（第 {error_step_no} 步）。")

    # 契约与前端都依赖「首个出错步骤 status=error」，这里是最后一道闸
    for step in steps:
        if step["step_no"] == error_step_no:
            step["status"] = "error"
            if not step["difference"]:
                step["difference"] = "这一步与标准思路不一致。"
    return steps


def normalize_knowledge_points(
    raw_points: Any, vocab: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """词表优先：code 命中就用词表里的名称，没命中再按名称/别名反查，最后才 UNMAPPED。"""
    collected: dict[str, dict[str, Any]] = {}
    for item in raw_points or []:
        if not isinstance(item, dict):
            continue
        code = _text(item.get("code"))
        name = _text(item.get("name"))
        confidence = _confidence(item.get("confidence"))

        if code in vocab:
            name = vocab[code]["name"]
        else:
            matched = match_vocab(name, vocab)
            if matched:
                code, name = matched, vocab[matched]["name"]
            else:
                code = "UNMAPPED"
                name = name or "未映射知识点"

        if code in collected:
            collected[code]["confidence"] = max(collected[code]["confidence"], confidence)
            continue
        collected[code] = {"code": code, "name": name, "confidence": confidence}

    points = sorted(collected.values(), key=lambda p: -p["confidence"])[:MAX_KNOWLEDGE_POINTS]
    for index, point in enumerate(points):
        point["role"] = "primary" if index == 0 else "secondary"
    return points


def match_vocab(name: str, vocab: dict[str, dict[str, Any]]) -> str | None:
    """按中文名/别名反查 code。

    匹配顺序：精确名称 → 精确别名 → 包含匹配（取最长候选）。
    不能一上来就用 `in` 判断：`最值` 这种短别名会命中「闭区间最值定理」，
    把 code 绑到错误的考点上。
    """
    if not name:
        return None
    if name in vocab:
        return name

    for code, entry in vocab.items():
        if entry["name"] == name:
            return code
    for code, entry in vocab.items():
        if name in entry.get("aliases", []):
            return code

    best_code, best_len = None, 0
    for code, entry in vocab.items():
        for candidate in [entry["name"], *entry.get("aliases", [])]:
            if not candidate:
                continue
            if (candidate in name or name in candidate) and len(candidate) > best_len:
                best_code, best_len = code, len(candidate)
    return best_code