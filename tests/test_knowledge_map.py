"""知识点两级标签：上位 code 的 children 展开，以及 50 题 gold 的映射覆盖（#64 第 6 条）。"""

import json
from pathlib import Path

import pytest

from ai.rag import expand_codes, load_vocab
from ai.schema import match_vocab

ROOT = Path(__file__).resolve().parent.parent
EVAL_DATASET = ROOT / "data" / "eval_dataset.json"


@pytest.fixture(scope="module")
def vocab():
    return load_vocab()


@pytest.fixture(scope="module")
def gold_points():
    items = json.loads(EVAL_DATASET.read_text(encoding="utf-8"))
    return [point for item in items for point in item["knowledge_point"]]


@pytest.fixture(scope="module")
def gold_primary():
    items = json.loads(EVAL_DATASET.read_text(encoding="utf-8"))
    return [item["knowledge_point"][0] for item in items]


def test_gold_primary_mapping_reaches_45_of_50(vocab, gold_primary):
    unmapped = [phrase for phrase in gold_primary if not match_vocab(phrase, vocab)]
    assert len(gold_primary) == 50
    assert len(gold_primary) - len(unmapped) >= 45, f"未映射 {unmapped}"


def test_every_gold_point_phrase_maps(vocab, gold_points):
    unmapped = sorted({phrase for phrase in gold_points if not match_vocab(phrase, vocab)})
    assert unmapped == [], f"未映射的知识点名 {unmapped}"


def test_children_point_to_existing_leaf_codes(vocab):
    for code, entry in vocab.items():
        for child in entry["children"]:
            assert child in vocab, f"{code} 的 children 指向不存在的 code：{child}"
            assert vocab[child]["children"] == [], f"{child} 不应再有 children（只支持一级）"


def test_expand_codes_includes_children(vocab):
    assert expand_codes(["CALC-LIMIT"], vocab) == ["CALC-LIMIT", "CALC-LIMIT-EQUIV"]
    assert expand_codes(["CALC-DERIV"], vocab) == ["CALC-DERIV", "CALC-DERIV-CHAIN"]
    assert expand_codes(["CALC-DEF-INTEGRAL"], vocab) == [
        "CALC-DEF-INTEGRAL",
        "CALC-INTEGRAL-PARTS",
        "CALC-INTEGRAL-SUBST",
    ]
    assert expand_codes(["CALC-INDEF-INTEGRAL"], vocab) == [
        "CALC-INDEF-INTEGRAL",
        "CALC-INTEGRAL-PARTS",
        "CALC-INTEGRAL-SUBST",
    ]
    assert expand_codes(["CALC-SERIES"], vocab) == ["CALC-SERIES"]
    assert expand_codes(["UNMAPPED", "NOT-A-CODE"], vocab) == []


def test_limit_phrases_map_to_parent_not_equiv(vocab):
    for phrase in ("极限计算", "极限运算", "洛必达法则", "洛必达", "重要极限", "求极限", "极限存在"):
        assert match_vocab(phrase, vocab) == "CALC-LIMIT"
    assert match_vocab("等价无穷小", vocab) == "CALC-LIMIT-EQUIV"
