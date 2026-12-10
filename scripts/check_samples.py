#!/usr/bin/env python
"""校验标注样本、统计分布、比对两人一致率。

用法：
    python scripts/check_samples.py data/samples/eval-50.jsonl
    python scripts/check_samples.py data/samples/eval-50.jsonl --expect 50
    python scripts/check_samples.py data/samples/trial/anno-a.jsonl --compare data/samples/trial/anno-b.jsonl

只依赖标准库。字段口径见 docs/labeling-guide.md §7，退出码 1 表示存在硬错误。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VOCAB = ROOT / "ai" / "rag" / "knowledge_points.json"

ERROR_TYPES = ("concept_confusion", "formula_misuse", "logic_gap", "calculation_slip", "misreading")
SUBJECTS = ("math", "physics", "chemistry", "other")
TOPICS = ("高数", "线代", "概率", "离散", "其他")
REQUIRED = ("id", "source", "subject", "topic", "question", "student_answer", "label", "annotator", "annotated_at")
# schema.json 里这两层都是 additionalProperties: false，多余字段会静默通过校验、
# 再被下游（评测脚本、比对）当成不存在——所以在这里显式拦下。
TOP_LEVEL_KEYS = REQUIRED + ("note",)
LABEL_KEYS = ("is_correct", "error_step_no", "error_type", "secondary_types", "knowledge_points", "step_total")


def load_vocab() -> set[str]:
    data = json.loads(VOCAB.read_text(encoding="utf-8"))
    return {item["code"] for item in data}


def load_jsonl(path: Path) -> list[dict]:
    records: list[dict] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path.name}:{lineno} 不是合法 JSON：{exc.msg}") from exc
        if not isinstance(record, dict):
            raise ValueError(f"{path.name}:{lineno} 不是 JSON 对象")
        record["__line__"] = lineno
        records.append(record)
    return records


def check_record(record: dict, vocab: set[str]) -> list[str]:
    where = f"{record.get('__line__', '?')} 行 {record.get('id', '<无 id>')}"
    problems: list[str] = []

    missing = [key for key in REQUIRED if key not in record]
    if missing:
        return [f"{where}: 缺字段 {missing}"]

    extra = [key for key in record if key not in TOP_LEVEL_KEYS and key != "__line__"]
    if extra:
        problems.append(f"{where}: 顶层有 schema 之外的字段 {extra}")

    label = record["label"]
    if not isinstance(label, dict):
        return problems + [f"{where}: label 必须是对象，当前是 {type(label).__name__}"]

    extra_label = [key for key in label if key not in LABEL_KEYS]
    if extra_label:
        problems.append(
            f"{where}: label 内有 schema 之外的字段 {extra_label}"
            f"（label 只允许 {list(LABEL_KEYS)}；说明性文字放顶层 note）"
        )

    if record["subject"] not in SUBJECTS:
        problems.append(f"{where}: subject={record['subject']!r} 不在 {SUBJECTS}")
    if record["topic"] not in TOPICS:
        problems.append(f"{where}: topic={record['topic']!r} 不在 {TOPICS}")
    if not str(record["question"].get("text", "")).strip():
        problems.append(f"{where}: question.text 为空")
    if not str(record["student_answer"].get("text", "")).strip():
        problems.append(f"{where}: student_answer.text 为空")

    is_correct = label.get("is_correct")
    error_type = label.get("error_type")
    step_no = label.get("error_step_no")
    seconds = label.get("secondary_types") or []
    points = label.get("knowledge_points") or []
    step_total = label.get("step_total")

    if not isinstance(is_correct, bool):
        problems.append(f"{where}: label.is_correct 必须是布尔值")
    if not isinstance(step_total, int) or step_total < 1:
        problems.append(f"{where}: label.step_total 必须是 ≥1 的整数")

    if is_correct:
        if error_type is not None or step_no is not None:
            problems.append(f"{where}: is_correct=true 时 error_type 与 error_step_no 必须为 null")
        if seconds:
            problems.append(f"{where}: is_correct=true 时 secondary_types 必须为空")
    else:
        if error_type not in ERROR_TYPES:
            problems.append(f"{where}: error_type={error_type!r} 不在五类枚举内")
        if not isinstance(step_no, int) or isinstance(step_no, bool) or step_no < 1:
            problems.append(f"{where}: 判错时必须给 error_step_no（≥1 的整数）")
        elif isinstance(step_total, int) and step_no > step_total:
            problems.append(f"{where}: error_step_no={step_no} 超过 step_total={step_total}")

    for item in seconds:
        if item not in ERROR_TYPES:
            problems.append(f"{where}: secondary_types 含未知值 {item!r}")
        if item == error_type:
            problems.append(f"{where}: secondary_types 不应重复主错因 {item!r}")
    if len(seconds) > 2:
        problems.append(f"{where}: secondary_types 最多 2 个，当前 {len(seconds)}")

    if not 1 <= len(points) <= 3:
        problems.append(f"{where}: knowledge_points 需要 1–3 个，当前 {len(points)}")
    if len(set(points)) != len(points):
        problems.append(f"{where}: knowledge_points 有重复 code")
    for code in points:
        if code != "UNMAPPED" and code not in vocab:
            problems.append(f"{where}: 知识点 {code!r} 不在词表内（未知知识点请写 UNMAPPED）")

    return problems


def summarize(records: list[dict]) -> None:
    total = len(records)
    types = Counter()
    subjects = Counter()
    unmapped = 0
    correct = 0
    for record in records:
        label = record["label"]
        subjects[record["topic"]] += 1
        if label["is_correct"]:
            correct += 1
        else:
            types[label["error_type"]] += 1
        if "UNMAPPED" in (label.get("knowledge_points") or []):
            unmapped += 1

    print(f"共 {total} 条：判错 {total - correct} 条，全对 {correct} 条")
    print("错因分布：" + ("，".join(f"{k} {types[k]}" for k in ERROR_TYPES)))
    print("学科分布：" + "，".join(f"{k} {subjects[k]}" for k in TOPICS if subjects[k]))
    if unmapped:
        print(f"UNMAPPED 出现在 {unmapped} 条记录里（超过 3 条就该扩词表了）")


def agreement(name_a: str, a: list[dict], name_b: str, b: list[dict]) -> None:
    by_id_a = {r["id"]: r for r in a}
    by_id_b = {r["id"]: r for r in b}
    shared = [key for key in by_id_a if key in by_id_b]
    if not shared:
        print("两份文件没有相同的 id，无法比对")
        return

    type_hit = step_hit = step_near = primary_hit = 0
    top3 = 0.0
    for key in shared:
        la, lb = by_id_a[key]["label"], by_id_b[key]["label"]
        type_hit += la.get("error_type") == lb.get("error_type")
        step_hit += la.get("error_step_no") == lb.get("error_step_no")
        step_a, step_b = la.get("error_step_no"), lb.get("error_step_no")
        if step_a is not None and step_b is not None:
            step_near += abs(step_a - step_b) <= 1
        pa = (la.get("knowledge_points") or [None])[0]
        pb = (lb.get("knowledge_points") or [None])[0]
        primary_hit += pa == pb
        sa, sb = set(la.get("knowledge_points") or []), set(lb.get("knowledge_points") or [])
        # 分母取两者中较多的一方，不是常数 3：规范 §6 明确「1 个够就写 1 个，不要凑数」。
        # 用 3 会把「两人都只写 1 个且完全相同」记成 33%，等于惩罚规范自己鼓励的写法。
        denom = max(len(sa), len(sb))
        if denom:
            top3 += len(sa & sb) / denom

    n = len(shared)
    print(f"共同题数：{n}")
    print(f"错因一致率：{type_hit}/{n} = {type_hit / n:.0%}")
    print(f"首错步骤一致率：{step_hit}/{n} = {step_hit / n:.0%}（±1 步内 {step_near}/{n} = {step_near / n:.0%}）")
    print(f"primary 知识点一致率：{primary_hit}/{n} = {primary_hit / n:.0%}")
    print(f"知识点交集率：{top3 / n:.0%}（分母取每题较多的一方）")
    if type_hit < n:
        diff = [key for key in shared if by_id_a[key]["label"].get("error_type") != by_id_b[key]["label"].get("error_type")]
        print(f"{name_a} 与 {name_b} 错因分歧：{', '.join(diff)}")


def main() -> int:
    parser = argparse.ArgumentParser(description="校验标注样本并统计分布")
    parser.add_argument("path", type=Path, help="待校验的 .jsonl 文件")
    parser.add_argument("--compare", type=Path, help="另一份标注文件，用于计算一致率")
    parser.add_argument("--expect", type=int, help="期望的条数，例如 50")
    args = parser.parse_args()

    if not args.path.exists():
        print(f"文件不存在：{args.path}")
        return 1

    vocab = load_vocab()
    records = load_jsonl(args.path)
    problems: list[str] = []
    seen: Counter = Counter()
    for record in records:
        seen[record.get("id")] += 1
        problems.extend(check_record(record, vocab))
    for key, count in seen.items():
        if key and count > 1:
            problems.append(f"id 重复：{key} 出现 {count} 次")

    if args.expect is not None and len(records) != args.expect:
        problems.append(f"条数为 {len(records)}，期望 {args.expect}")

    if problems:
        print(f"发现 {len(problems)} 个问题：")
        for item in problems:
            print("  - " + item)
        return 1

    print(f"{args.path.name} 校验通过")
    summarize(records)
    if args.compare:
        if not args.compare.exists():
            print(f"文件不存在：{args.compare}")
            return 1
        other = load_jsonl(args.compare)
        # 第二份文件也要校验：只校验 A 的话，B 少个字段会让下面的比对直接 KeyError，
        # 标注的人对着 traceback 猜自己哪条写错了。宁可先报「第几行哪条缺什么」。
        other_problems: list[str] = []
        for record in other:
            other_problems.extend(check_record(record, vocab))
        if other_problems:
            print(f"{args.compare.name} 有 {len(other_problems)} 个问题，先修再比对：")
            for item in other_problems:
                print("  - " + item)
            return 1
        agreement(args.path.stem, records, args.compare.stem, other)
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())