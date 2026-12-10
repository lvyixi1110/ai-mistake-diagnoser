"""RAG 检索：从受控题库里捞相关题，同考点优先。

一期不接向量库——题库只有几十道，先把「按知识点 + 题干相似度」做到可用，
避免为了一次演示引入 embedding 服务和额外延迟。接口保持 `search(k=...)`，
二期换向量检索时上层不用改。跨考点只收题干近乎相同的题，避免模板词误召回。

关键约束：**必须排除原题本身**。上一版示例就出现过「相似题 = 同一道题改问法」，
等于没换，评测时会被判为考点不匹配。
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from ..errors import RAGUnavailableError

_DIR = Path(__file__).resolve().parent
_BANK_FILE = _DIR / "questions.json"

_STRIP = re.compile(r"[\s，。；：、（）()【】\[\]？?！!·,.;:]+")
_KP_WEIGHT = 3.0
_TEXT_WEIGHT = 0.8
# 无考点匹配时，题干相似度必须过半才召回。0.3 左右会被「求极限」「lim(」「x→」
# 这类模板词拉高，把解法完全不同的题混进来；有考点匹配则不受此限。
_TEXT_ONLY_MIN_SIM = 0.5


def _normalize(text: str) -> str:
    return _STRIP.sub("", text or "").lower()


def _bigrams(text: str) -> set[str]:
    normalized = _normalize(text)
    if len(normalized) < 2:
        return {normalized} if normalized else set()
    return {normalized[i : i + 2] for i in range(len(normalized) - 1)}


def _similarity(left: str, right: str) -> float:
    a, b = _bigrams(left), _bigrams(right)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


class QuestionBank:
    """受控题库。只读，进程内缓存。"""

    def __init__(self, items: Iterable[dict[str, Any]]) -> None:
        self._items = [item for item in items if item.get("text")]

    def __len__(self) -> int:
        return len(self._items)

    @classmethod
    def load(cls, path: Path | None = None) -> "QuestionBank":
        target = path or _BANK_FILE
        try:
            raw = json.loads(Path(target).read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise RAGUnavailableError(f"题库文件不存在：{target}") from exc
        except json.JSONDecodeError as exc:
            raise RAGUnavailableError(f"题库文件不是合法 JSON：{target}") from exc
        if not isinstance(raw, list):
            raise RAGUnavailableError("题库格式应为题目对象数组。")
        return cls(raw)

    def search(
        self,
        *,
        knowledge_points: Iterable[str],
        exclude_text: str = "",
        k: int = 3,
    ) -> list[dict[str, Any]]:
        """同考点优先；没有同考点时，只在题干近乎相同时跨考点召回。"""
        if k <= 0:
            return []
        wanted = {code for code in knowledge_points if code and code != "UNMAPPED"}
        excluded = _normalize(exclude_text)

        scored: list[tuple[float, dict[str, Any]]] = []
        for item in self._items:
            if excluded and _normalize(item["text"]) == excluded:
                continue
            similarity = _similarity(item["text"], exclude_text)
            if item.get("knowledge_point") in wanted:
                score = _KP_WEIGHT + _TEXT_WEIGHT * similarity
            elif similarity >= _TEXT_ONLY_MIN_SIM:
                score = _TEXT_WEIGHT * similarity
            else:
                continue
            scored.append((score, item))

        scored.sort(key=lambda pair: (-pair[0], pair[1].get("difficulty", "")))
        return [
            {
                "text": item["text"],
                "knowledge_point": item.get("knowledge_point", "UNMAPPED"),
                "difficulty": item.get("difficulty", "medium"),
                "answer_available": False,
            }
            for _, item in scored[:k]
        ]


@lru_cache(maxsize=1)
def load_bank() -> QuestionBank:
    return QuestionBank.load()