#!/usr/bin/env python3
"""按 #18 口径，用一份预测缓存离线复算知识点与相似题指标（不调模型、零费用）。

为什么单独成脚本
----------------
`eval_script.py` 只算错因与对错；知识点一致率、Top-3 命中率、相似题覆盖要靠
「预测缓存 + 词表 + 题库」三样离线复算。这三项的判定规则容易各自发挥（gold 中文名
怎么映射成 code、父子关系算不算命中、上位 code 要不要先展开），所以把口径钉死在这里，
报告里的数字必须由本脚本产出，不再手工数。

口径（与 docs/eval-report.md §1、§3.4、§4.2 一致）
------------------------------------------------
- gold 中文名 → code：走 `ai.schema.match_vocab`（同名 → 别名 → 包含），映射不到的题不进分母
- primary 一致率：预测的**第一个** code 与 gold 的**第一个** code 比较
- 精确 = code 完全相同；含上位 = 父子任一侧命中（`children` 双向）
- Top-3：gold primary 是否出现在预测前 3 个 code 里
- 相似题：预测的 code 先经 `expand_codes` 展开（与生产链路一致），再查题库 `k=3`、排除原题
- `UNMAPPED` / 空知识点单列占比，**不进** primary 的分母分子（但题数仍计入分母）

用法
----
    python scripts/eval_kp_metrics.py                              # 默认 = 交付口径缓存
    python scripts/eval_kp_metrics.py --predictions data/eval_predictions.flash_v022.json   # 消融：开思考链
    python scripts/eval_kp_metrics.py --predictions data/eval_predictions.json --json      # 历史：chat v0.2.1
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from ai.rag.retriever import QuestionBank  # noqa: E402
from ai.rag.vocab import expand_codes, load_vocab  # noqa: E402
from ai.schema import match_vocab  # noqa: E402

ERROR_TYPES = {
    "concept_confusion": "概念混淆",
    "formula_misuse": "公式误用",
    "logic_gap": "逻辑漏洞",
    "calculation_slip": "计算笔误",
    "misreading": "审题错误",
}
DEFAULT_DATASET = _ROOT / "data" / "eval_dataset.json"
# 默认读「交付口径」的那份缓存：flash + 提示词 v0.2.2 + 关闭思考链。
# 之前默认指向 flash_v022.json（思考链**开启**，78.05%），与生产链路口径不一致，
# 照文档直接跑会拿到一个不可比的数字（#96）。
DEFAULT_PREDICTIONS = _ROOT / "data" / "eval_predictions.flash_v022_nothink.json"


def load_items(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if isinstance(data, dict) and "items" in data:
        data = data["items"]
    if not isinstance(data, list):
        raise SystemExit(f"{path} 顶层必须是 JSON 数组。")
    return data


def pct(hit: int, total: int) -> str:
    return f"{hit}/{total} = {hit / total * 100:.2f}%" if total else "0/0"


def main() -> int:
    parser = argparse.ArgumentParser(description="离线复算知识点与相似题指标")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--predictions", type=Path, default=DEFAULT_PREDICTIONS)
    parser.add_argument("--json", action="store_true", help="输出 JSON，便于机器读取")
    args = parser.parse_args()

    vocab = load_vocab()
    raw = json.loads((_ROOT / "ai" / "rag" / "knowledge_points.json").read_text(encoding="utf-8"))
    children = {entry["code"]: entry.get("children", []) for entry in raw}
    items = load_items(args.dataset)
    blob = json.loads(args.predictions.read_text(encoding="utf-8"))
    preds = blob["items"] if isinstance(blob, dict) else blob
    pred = {row["id"]: row for row in preds}
    bank = QuestionBank.load()

    def related(left: str, right: str) -> bool:
        return left == right or left in children.get(right, []) or right in children.get(left, [])

    unmapped_items: list[int] = []
    failed: list[int] = []
    zero_cover: list[int] = []
    zero_by_code: Counter[str] = Counter()
    per_type_hit: Counter[str] = Counter()
    per_type_total: Counter[str] = Counter()
    coverage: list[int] = []

    total = primary = primary_up = top3 = top3_up = 0
    wrong = wrong_hit = correct = false_alarm = missed = 0

    for item in items:
        gold_codes = [code for code in (match_vocab(name, vocab) for name in item["knowledge_point"]) if code]
        if not gold_codes:
            # gold 本身映射不到词表：数据集问题，任何预测都不该背这个分母
            continue
        record = pred.get(item["id"]) or {}
        if record.get("error"):
            failed.append(item["id"])
            continue
        codes = record.get("knowledge_points") or []
        total += 1

        if not codes or codes == ["UNMAPPED"]:
            unmapped_items.append(item["id"])
        if codes and codes[0] == gold_codes[0]:
            primary += 1
        if codes and related(gold_codes[0], codes[0]):
            primary_up += 1
        if gold_codes[0] in codes[:3]:
            top3 += 1
        if codes and any(related(gold_codes[0], code) for code in codes[:3]):
            top3_up += 1

        hits = bank.search(
            knowledge_points=expand_codes(codes, vocab), k=3, exclude_text=item["question"]
        )
        coverage.append(len(hits))
        if not hits:
            zero_cover.append(item["id"])
            zero_by_code[codes[0] if codes else "NONE"] += 1

        if item["is_correct"]:
            correct += 1
            if record.get("error_type"):
                false_alarm += 1
        else:
            wrong += 1
            per_type_total[item["error_type"]] += 1
            if not record.get("error_type"):
                missed += 1
            elif ERROR_TYPES.get(record["error_type"]) == item["error_type"]:
                wrong_hit += 1
                per_type_hit[item["error_type"]] += 1

    avg_cover = sum(coverage) / len(coverage) if coverage else 0.0
    full_cover = sum(1 for count in coverage if count >= 3)
    binary_correct = (wrong - missed) + (correct - false_alarm)
    result = {
        "predictions": str(args.predictions),
        "model": blob.get("model") if isinstance(blob, dict) else None,
        "prompt_version": blob.get("prompt_version") if isinstance(blob, dict) else None,
        "dataset": str(args.dataset),
        "bank_size": len(bank),
        "denominator": total,
        "failed": failed,
        "unmapped": unmapped_items,
        "primary_exact": {"hit": primary, "total": total},
        "primary_with_parent": {"hit": primary_up, "total": total},
        "top3_exact": {"hit": top3, "total": total},
        "top3_with_parent": {"hit": top3_up, "total": total},
        "similar": {
            "avg": round(avg_cover, 2),
            "full": full_cover,
            "zero": zero_cover,
            "zero_by_code": dict(zero_by_code),
        },
        "error_type": {
            "hit": wrong_hit,
            "total": wrong,
            "per_type": {name: [per_type_hit[name], per_type_total[name]] for name in per_type_total},
        },
        "false_alarm": {"hit": false_alarm, "total": correct},
        "missed": {"hit": missed, "total": wrong},
        "binary_correct": {"hit": binary_correct, "total": total},
    }

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    print(f"预测 {args.predictions.name} | 模型 {result['model']} | 提示词 {result['prompt_version']}")
    print(f"题库 {len(bank)} 道 | 分母 {total} | 调用失败 {len(failed)} {failed or ''}")
    print(f"UNMAPPED / 空知识点: {pct(len(unmapped_items), total)} {unmapped_items or ''}")
    print(f"primary 精确: {pct(primary, total)} | 含上位: {pct(primary_up, total)}")
    print(f"Top-3 精确: {pct(top3, total)} | 含上位: {pct(top3_up, total)}")
    print(
        f"相似题: 平均 {avg_cover:.2f} 道 | 满 3 道 {full_cover}/{total} | 零覆盖 {len(zero_cover)} {zero_cover}"
    )
    if zero_by_code:
        print(f"  零覆盖按 code: {dict(zero_by_code)}")
    print(
        f"错因: {pct(wrong_hit, wrong)} | 全对误报: {pct(false_alarm, correct)} | "
        f"漏报: {pct(missed, wrong)} | 对错: {pct(binary_correct, total)}"
    )
    print("  每类: " + "，".join(f"{name} {per_type_hit[name]}/{per_type_total[name]}" for name in per_type_total))

    print("\n--- 可直接贴进 docs/eval-report.md §1 ---")
    print(f"| 知识点 primary 一致率（精确 / 含上位） | **{pct(primary, total)} / {pct(primary_up, total)}** |")
    print(f"| 知识点 Top-3 命中率（精确 / 含上位） | **{pct(top3, total)} / {pct(top3_up, total)}** |")
    print(
        f"| 相似题考点匹配度 | 平均 **{avg_cover:.2f} 道**；满 3 道 **{full_cover}/{total}**；"
        f"零覆盖 **{len(zero_cover)}/{total}** |"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
