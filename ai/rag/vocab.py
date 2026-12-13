"""知识点词表：受控标签，模型不许自创 code。

权威文档是 `docs/knowledge-points.md`，机器可读副本是本目录的
`knowledge_points.json`；`tests/test_knowledge_vocab.py` 会校验两者一致。
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

_DIR = Path(__file__).resolve().parent
_VOCAB_FILE = _DIR / "knowledge_points.json"


@lru_cache(maxsize=1)
def load_vocab() -> dict[str, dict[str, Any]]:
    """返回 {code: {"code", "name", "aliases"}}；按 code 索引便于 O(1) 校验。"""
    raw = json.loads(_VOCAB_FILE.read_text(encoding="utf-8"))
    vocab: dict[str, dict[str, Any]] = {}
    for item in raw:
        vocab[item["code"]] = {
            "code": item["code"],
            "name": item["name"],
            "aliases": item.get("aliases", []),
            "children": item.get("children", []),
        }
    return vocab


def expand_codes(codes: Iterable[str], vocab: dict[str, dict[str, Any]]) -> list[str]:
    """把上位 code 展开为「自身 + children」，供题库检索使用。

    上位 code（如 `CALC-DERIV`）本身不一定有题库题，但它指向的细分 code
    （`children`）有；不展开会检索不到同考点题。
    """
    out: list[str] = []
    for code in codes:
        entry = vocab.get(code)
        if not entry:
            continue
        out.append(code)
        out.extend(entry.get("children", []))
    return list(dict.fromkeys(out))


def prompt_lines(vocab: dict[str, dict[str, Any]]) -> str:
    """拼成提示词里的一段词表，模型照着抄 code 就行。"""
    lines = []
    for entry in vocab.values():
        aliases = "/".join(entry["aliases"][:3])
        suffix = f"（别名：{aliases}）" if aliases else ""
        lines.append(f"- {entry['code']} {entry['name']}{suffix}")
    return "\n".join(lines)