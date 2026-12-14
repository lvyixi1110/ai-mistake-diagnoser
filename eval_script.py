#!/usr/bin/env python3
"""50 道高数评测集：结构校验 + 错因辨别一致率评测。

用法（在仓库根目录执行）：

    python eval_script.py                  # 只校验数据集；有预测缓存时顺带算一致率
    python eval_script.py --run-model      # 调真实模型跑 50 题，写缓存后再算一致率
    python eval_script.py --limit 5        # 先跑前 5 题试水，结果写 eval_predictions.limit5.json
    python eval_script.py --calibration --run-model   # 6 道校准题，含知识点与 RAG
    python eval_script.py --predictions data/eval_predictions.ablation_thinking.json

--run-model 需要 .env（或环境变量）里配好 LLM_API_KEY、LLM_BASE_URL、LLM_MODEL，
每次调用都会产生费用：错题会走 verdict + steps 两次模型调用。

注意：试水（--limit）只统计实际跑过的题，不会把未跑的题计入分母；
默认缓存文件也不会被更少的预测覆盖。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DEFAULT_DATASET = ROOT / "data" / "eval_dataset.json"
# 默认读**交付基线**：deepseek-flash + 提示词 v0.2.2 + 关闭思考链（与生产同口径）。
# 不带 --predictions 跑出来的必须就是 README / 报告里声明的数（错因 30/41 = 73.17%、
# 对错 47/50 = 94.00%）。其余缓存按命名区分基线 / 消融 / 历史，见 README §9 目录树。
DEFAULT_PREDICTIONS = ROOT / "data" / "eval_predictions.baseline.json"
DEFAULT_CALIBRATION = ROOT / "data" / "samples" / "calibration" / "calib-set.jsonl"
DEFAULT_CALIB_PREDICTIONS = ROOT / "data" / "calib_predictions.json"

# 数据集里是中文错因，ai/ 链路返回的是契约里的英文 code。
ERROR_TYPES = {
    "concept_confusion": "概念混淆",
    "formula_misuse": "公式误用",
    "logic_gap": "逻辑漏洞",
    "calculation_slip": "计算笔误",
    "misreading": "审题错误",
}
CN_TO_CODE = {cn: code for code, cn in ERROR_TYPES.items()}


def load_dataset(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if isinstance(data, dict) and "items" in data:
        data = data["items"]
    if not isinstance(data, list):
        raise SystemExit(f"{path} 顶层必须是 JSON 数组。")
    return data


def validate(items: list[dict[str, Any]]) -> list[str]:
    problems: list[str] = []
    ids = [item.get("id") for item in items]
    if len(ids) != len(set(ids)):
        problems.append("存在重复 id。")
    if any(not isinstance(qid, int) or qid < 1 for qid in ids):
        problems.append("id 必须是正整数。")
    if ids != sorted(ids):
        problems.append(f"id 必须按升序排列（允许缺号）：{ids[:5]}...")

    for item in items:
        qid = item.get("id")
        for field in ("question", "wrong_solution", "standard_solution"):
            if not str(item.get(field, "")).strip():
                problems.append(f"id={qid} 的 {field} 为空。")
        is_correct = item.get("is_correct")
        if not isinstance(is_correct, bool):
            problems.append(f"id={qid} 缺少布尔字段 is_correct。")
        error_type = item.get("error_type")
        if is_correct is True:
            if error_type is not None:
                problems.append(f"id={qid} 判为全对时 error_type 必须为 null。")
        elif error_type not in CN_TO_CODE:
            problems.append(f"id={qid} 的 error_type 不在五类之内：{error_type!r}")
        points = item.get("knowledge_point")
        if not isinstance(points, list) or not points:
            problems.append(f"id={qid} 的 knowledge_point 必须是非空数组。")
        elif len(points) > 3:
            problems.append(f"id={qid} 的 knowledge_point 超过 3 个。")
    return problems


def print_summary(items: list[dict[str, Any]]) -> None:
    wrong = sum(1 for item in items if not item["is_correct"])
    print(f"数据集: {DEFAULT_DATASET.relative_to(ROOT).as_posix()}")
    print(f"题数: {len(items)}（错题 {wrong} / 全对 {len(items) - wrong}）")
    print("错因分布（仅错题）:")
    counts = Counter(item["error_type"] for item in items if not item["is_correct"])
    for code, cn in ERROR_TYPES.items():
        print(f"  {cn:<4} {counts.get(cn, 0):>3}")
    points = {point for item in items for point in item["knowledge_point"]}
    print(f"知识点标签: {len(points)} 个去重")


def load_env() -> None:
    """.env 里的变量补进 os.environ；已存在的环境变量优先。"""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


def build_client():
    from ai.client import LLMClient

    api_key = os.environ.get("LLM_API_KEY", "").strip()
    base_url = os.environ.get("LLM_BASE_URL", "").strip()
    model = os.environ.get("LLM_MODEL", "").strip()
    if not (api_key and base_url and model):
        raise SystemExit(
            "未配置模型：请在 .env 里填 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL，"
            "再运行 python eval_script.py --run-model。"
        )
    json_mode = os.environ.get("LLM_JSON_MODE", "true").strip().lower() != "false"
    # 评测口径必须能对齐生产：backend 会把 LLM_THINKING_DISABLED / 超时传给客户端
    # （backend/app/services/diagnosis.py），这里漏传会让评测开着思考链、生产关着，
    # 两套数字不可比（#72 评审指出）。默认值保持原行为：30s、不注入 thinking。
    timeout = float(os.environ.get("LLM_TIMEOUT_SECONDS", "30") or 30)
    thinking_disabled = os.environ.get("LLM_THINKING_DISABLED", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    return LLMClient(
        base_url=base_url,
        api_key=api_key,
        model=model,
        json_mode=json_mode,
        timeout=timeout,
        thinking_disabled=thinking_disabled,
    )


def run_model(items: list[dict[str, Any]], client, limit: int | None) -> list[dict[str, Any]]:
    from ai.pipeline import diagnose

    targets = items[:limit] if limit else items
    predictions: list[dict[str, Any]] = []
    for index, item in enumerate(targets, start=1):
        try:
            result = diagnose.run(
                question=item["question"],
                answer=item["wrong_solution"],
                client=client,
                need_similar=False,
            )
            prediction = {
                "id": item["id"],
                "error_type": result.verdict["error_type"],
                "knowledge_points": [p["code"] for p in result.knowledge_points],
            }
        except Exception as exc:  # 单题失败不中断整轮
            prediction = {"id": item["id"], "error_type": None, "error": str(exc)}
        predictions.append(prediction)
        if index % 10 == 0 or index == len(targets):
            print(f"  已跑 {index}/{len(targets)} 题")
    return predictions


def load_calibration(path: Path) -> list[dict[str, Any]]:
    items = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            items.append(json.loads(line))
    return items


def run_calibration(items: list[dict[str, Any]], client) -> list[dict[str, Any]]:
    from ai.pipeline import diagnose

    results: list[dict[str, Any]] = []
    for index, item in enumerate(items, start=1):
        try:
            result = diagnose.run(
                question=item["question"]["text"],
                answer=item["student_answer"]["text"],
                client=client,
                need_similar=True,
            )
            record = {
                "id": item["id"],
                "is_correct": result.verdict["is_correct"],
                "error_type": result.verdict["error_type"],
                "summary": result.verdict["summary"],
                "steps": len(result.steps),
                "knowledge_points": [p["code"] for p in result.knowledge_points],
                "similar": [
                    {"knowledge_point": p.get("knowledge_point", ""), "text": p.get("text", "")[:80]}
                    for p in result.similar_questions
                ],
            }
        except Exception as exc:  # 单题失败不中断
            record = {"id": item["id"], "error": str(exc)}
        results.append(record)
        print(f"  已跑 {index}/{len(items)} 题")
    return results


def report_calibration(
    calibration: list[dict[str, Any]], predictions: list[dict[str, Any]], model: str | None
) -> None:
    """打印逐题对错与四项指标。

    三种题必须分开算，否则四个数字会互相打架：

    1. **未运行**（缓存里没有这条）——没跑过，不算失败，也不进任何分母。否则一加新题，
       旧指标就被稀释成「X/6 = 66%」，读者会以为模型退步了。
    2. **调用失败**（有记录但报 `error`）——算失败，不进分母，留在明细里。
    3. **全对样本**（gold `is_correct = true`）——它没有错因可比，进错因/知识点/相似题的
       分母会让「错因一致率」被一个没错因的样本蹭额度。单列「判对/判错」，不进分母；
       这与报告 §1「错因率只统计人工判错的题」、`data/samples/README.md` 的「分母仍是 5 道错解」
       是同一口径。
    """
    by_id = {p.get("id"): p for p in predictions}
    error_hits = primary_hits = top3_hits = 0
    similar_counts: list[int] = []
    failed = 0
    not_run = 0
    ran = 0  # 只数「gold 判错」的已跑样本——它就是下面各项指标的公共分母
    correct_ran = 0
    correct_hits = 0

    print(f"{'题号':<10}{'错因一致':<8}{'primary':<8}{'Top-3':<7}{'相似题':<5}")
    for item in calibration:
        if item["id"] not in by_id:
            not_run += 1
            print(f"{item['id']:<10}{'未运行':<8}")
            continue
        record = by_id[item["id"]]
        if record.get("error") or "error_type" not in record:
            failed += 1
            print(f"{item['id']:<10}{'调用失败':<8}")
            continue

        points = record.get("knowledge_points") or []
        gold = item["label"]

        if gold.get("is_correct"):
            # 全对样本：只看「有没有被误判成错题」，不参与错因/知识点/相似题的分母
            correct_ran += 1
            verdict_ok = record.get("is_correct") is True
            correct_hits += bool(verdict_ok)
            print(f"{item['id']:<10}{'判对' if verdict_ok else '误判成错题':<8}")
            continue

        ran += 1
        gold_error = ERROR_TYPES.get(gold["error_type"], gold["error_type"])
        predicted_error = ERROR_TYPES.get(record.get("error_type"), record.get("error_type"))
        error_ok = predicted_error == gold_error
        primary_ok = bool(points) and points[0] == gold["knowledge_points"][0]
        top3_ok = gold["knowledge_points"][0] in points[:3]
        similar_counts.append(len(record.get("similar") or []))
        error_hits += error_ok
        primary_hits += primary_ok
        top3_hits += top3_ok
        print(
            f"{item['id']:<10}{'是' if error_ok else '否':<9}{'是' if primary_ok else '否':<9}"
            f"{'是' if top3_ok else '否':<8}{len(record.get('similar') or []):<5}"
        )

    def ratio(n: int) -> str:
        return f"{n}/{ran} = {n / ran * 100:.2f}%" if ran else "0/0"

    if model:
        print(f"\n模型: {model}（缓存生成时）")
    if not_run:
        print(f"未运行: {not_run} 题（缓存里没有，不计入下面任何分母）")
    if failed:
        print(f"调用失败: {failed} 题")
    print(f"错因辨别一致率: {ratio(error_hits)}")
    print(f"primary 知识点一致率: {ratio(primary_hits)}")
    print(f"知识点 Top-3 命中率: {ratio(top3_hits)}")
    if similar_counts:
        print(
            f"相似题: 平均 {sum(similar_counts) / len(similar_counts):.1f} 道，"
            f"满 3 道的题 {sum(1 for n in similar_counts if n >= 3)}/{len(similar_counts)}"
        )
    if correct_ran:
        print(
            f"全对样本判对: {correct_hits}/{correct_ran}"
            "（只看是否误判成错题，不进上面任何分母）"
        )


def _display(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def limit_output_path(path: Path, limit: int | None) -> Path:
    """--limit 试水不写默认基线缓存，改写 eval_predictions.limitN.json。

    文件名固定为 `eval_predictions.limitN.json`（不用默认缓存的 stem）：默认已改成
    `eval_predictions.baseline.json`，再拼 stem 会得到 `eval_predictions.baseline.limit5.json`，
    与文档写的名字对不上——试水结果本就不属于「基线 / 消融 / 历史」三档。
    """
    if limit and path == DEFAULT_PREDICTIONS:
        return path.with_name(f"eval_predictions.limit{limit}{path.suffix}")
    return path


def save_predictions(predictions: list[dict[str, Any]], path: Path, model: str) -> bool:
    """写预测缓存。已有缓存条数更多时拒绝覆盖，避免试水把整轮基线冲掉。"""
    if path.exists():
        existing, _ = load_predictions(path)
        if existing is not None and len(predictions) < len(existing):
            print(
                f"拒绝覆盖 {_display(path)}：已有 {len(existing)} 条，"
                f"本次只有 {len(predictions)} 条。试水请用 --limit（会自动写到单独文件）。"
            )
            return False
    from ai.prompts import PROMPT_VERSION

    payload = {
        "model": model,
        "prompt_version": PROMPT_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "items": predictions,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return True


def load_predictions(path: Path) -> tuple[list[dict[str, Any]] | None, str | None]:
    if not path.exists():
        return None, None
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        return data.get("items", []), data.get("model")
    return data, None


def report_agreement(
    items: list[dict[str, Any]], predictions: list[dict[str, Any]], model: str | None
) -> None:
    by_id = {p.get("id"): p for p in predictions}
    total = len(items)
    wrong_ran = correct_ran = ran = failed = not_run = 0
    matched = missed = false_alarm = judged_correct = 0
    confusion: Counter[tuple[str, str]] = Counter()

    for item in items:
        prediction = by_id.get(item["id"])
        if prediction is None:
            not_run += 1
            continue
        if prediction.get("error"):
            failed += 1
            continue
        ran += 1
        if item["is_correct"]:
            correct_ran += 1
        else:
            wrong_ran += 1
        predicted = prediction.get("error_type")

        if item["is_correct"]:
            # 全对样本只看有没有误报：模型判对才正确。
            if predicted:
                false_alarm += 1
                confusion[("全对", ERROR_TYPES.get(predicted, predicted))] += 1
            else:
                judged_correct += 1
            continue

        # error_type 为 null 是模型的合法结论：它认为这份解法全对。
        if not predicted:
            missed += 1
            confusion[(item["error_type"], "判为全对")] += 1
            continue
        predicted_cn = ERROR_TYPES.get(predicted, predicted)
        if predicted_cn == item["error_type"]:
            matched += 1
        else:
            confusion[(item["error_type"], predicted_cn)] += 1

    def ratio(numerator: int, denominator: int) -> str:
        return f"{numerator}/{denominator} = {numerator / denominator * 100:.2f}%" if denominator else "0/0"

    if model:
        print(f"模型: {model}")
    scope = f"{ran}/{total} 题"
    if not_run:
        scope += f"（本次未跑 {not_run} 题，不计入分母）"
    if failed:
        scope += f"（调用失败 {failed} 题）"
    print(f"有效预测: {scope}")
    print(f"错因辨别一致率（{wrong_ran} 道错题）: {ratio(matched, wrong_ran)}")
    print(f"全对样本误报率（{correct_ran} 道）: {ratio(false_alarm, correct_ran)}")
    print(f"漏报（错题判成全对）: {ratio(missed, wrong_ran)}")
    binary_hits = (wrong_ran - missed) + judged_correct
    print(f"对错判断准确率: {ratio(binary_hits, ran)}")

    if confusion:
        print("主要分歧（人工 → AI）:")
        for (gold, predicted), count in confusion.most_common(5):
            print(f"  {gold} → {predicted}: {count} 题")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="50 道高数评测集校验与错因一致率评测")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--predictions", type=Path, default=DEFAULT_PREDICTIONS)
    parser.add_argument("--run-model", action="store_true", help="调真实模型跑评测并写预测缓存")
    parser.add_argument("--limit", type=int, default=None, help="只跑前 N 题，用于试水")
    parser.add_argument("--calibration", action="store_true", help="改用 6 道校准题，测知识点与 RAG")
    parser.add_argument("--calib-set", type=Path, default=DEFAULT_CALIBRATION)
    parser.add_argument("--calib-predictions", type=Path, default=DEFAULT_CALIB_PREDICTIONS)
    return parser.parse_args()


def run_calibration_mode(args: argparse.Namespace) -> int:
    if not args.calib_set.exists():
        print(f"找不到校准集: {args.calib_set}", file=sys.stderr)
        return 1
    calibration = load_calibration(args.calib_set)
    print("=" * 46)
    print("6 道校准题 · 真实诊断（含知识点与相似题）")
    print("=" * 46)

    predictions, model = load_predictions(args.calib_predictions)
    if args.run_model:
        load_env()
        client = build_client()
        model = getattr(client, "model", None)
        print("开始调用真实模型（含 RAG 相似题）...")
        predictions = run_calibration(calibration, client)
        save_predictions(predictions, args.calib_predictions, model or "")
        print(f"结果已写入 {_display(args.calib_predictions)}")
    elif predictions:
        print(f"读取结果缓存: {_display(args.calib_predictions)}")
    else:
        print("未找到校准结果，先运行：python eval_script.py --calibration --run-model")
        return 0

    print()
    report_calibration(calibration, predictions, model)
    return 0


def main() -> int:
    args = parse_args()
    if args.calibration:
        return run_calibration_mode(args)
    if not args.dataset.exists():
        print(f"找不到数据集: {args.dataset}", file=sys.stderr)
        return 1

    items = load_dataset(args.dataset)
    print("=" * 46)
    print("50 道高数评测集 · 校验与评测")
    print("=" * 46)
    print_summary(items)

    problems = validate(items)
    if problems:
        print(f"\n校验失败（{len(problems)} 项）:")
        for problem in problems[:20]:
            print(f"  - {problem}")
        return 1
    print("校验: 通过（id 唯一且升序、字段完整、错因五类之内）")

    predictions, model = load_predictions(args.predictions)
    if args.run_model:
        load_env()
        client = build_client()
        model = getattr(client, "model", None)
        print("\n开始调用真实模型（每题判错会调用 2 次）...")
        predictions = run_model(items, client, args.limit)
        output = limit_output_path(args.predictions, args.limit)
        if save_predictions(predictions, output, model or ""):
            print(f"预测已写入 {_display(output)}")
    elif predictions:
        print(f"\n读取预测缓存: {_display(args.predictions)}")

    print()
    if predictions:
        report_agreement(items, predictions, model)
    else:
        print("未找到模型预测，跳过一致率统计。")
        print("要得到真实基线，先配好 .env 再运行：python eval_script.py --run-model")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
