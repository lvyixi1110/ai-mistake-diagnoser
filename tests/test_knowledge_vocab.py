"""知识点词表一致性：docs/knowledge-points.md 是权威，json 是机器可读副本。

两边只改一处会让标签体系悄悄分叉，所以用测试钉住。
"""

import json
import re
from pathlib import Path

DOC = Path(__file__).resolve().parent.parent / "docs" / "knowledge-points.md"
JSON = Path(__file__).resolve().parent.parent / "ai" / "rag" / "knowledge_points.json"

_ROW = re.compile(r"^\|\s*`([A-Z][A-Z0-9-]+)`\s*\|\s*([^|]+?)\s*\|", re.M)


def _doc_rows() -> dict[str, str]:
    rows = _ROW.findall(DOC.read_text(encoding="utf-8"))
    assert rows, "docs/knowledge-points.md 里没有解析到任何词条"
    return {code: name for code, name in rows}


def test_doc_and_json_declare_same_codes_and_names():
    doc = _doc_rows()
    data = json.loads(JSON.read_text(encoding="utf-8"))
    machine = {item["code"]: item["name"] for item in data}

    assert doc == machine, (
        "词表不一致："
        f"只在文档里 {sorted(set(doc) - set(machine))}；"
        f"只在 json 里 {sorted(set(machine) - set(doc))}；"
        f"名称不同 {[c for c in set(doc) & set(machine) if doc[c] != machine[c]]}"
    )


def test_codes_follow_naming_rule():
    for code in _doc_rows():
        assert re.fullmatch(r"[A-Z]+(-[A-Z0-9]+)+", code), f"code 命名不合规：{code}"


def test_aliases_are_unique_across_vocab():
    data = json.loads(JSON.read_text(encoding="utf-8"))
    seen: dict[str, str] = {}
    for item in data:
        for alias in item.get("aliases", []):
            assert alias not in seen, f"别名 {alias} 同时属于 {seen.get(alias)} 与 {item['code']}"
            seen[alias] = item["code"]