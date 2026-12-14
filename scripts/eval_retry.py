#!/usr/bin/env python3
"""补跑评测缓存里失败的题（提高 max_tokens / 超时），不重跑已成功的题。

为什么需要它
------------
`eval_script.py --run-model` 走的是生产配置（`ai/pipeline/diagnose.py` 里
`max_tokens=2000`、`LLMClient` 默认 `timeout=30`）。`deepseek-flash` 会先出思考链，
长题（题干 + 错解都很长）容易在 2000 token 处 `finish_reason=length`，落到缓存里就是
一条 `{"id": ..., "error": "..."}`。这些题不是模型判不出，是输出被截断。

本脚本只挑缓存里 `error` 非空的题，用更大的 `max_tokens`（默认 6000）和更长的超时
（默认 120s）重跑，结果原地写回，其余题一行不动。这样报告里「补跑后」的口径可复现，
不需要再靠仓库外的一次性脚本。

用法
----
    # 1) 正常跑一轮（会失败几题）
    LLM_MODEL=deepseek-flash python eval_script.py --run-model \
      --predictions data/eval_predictions.ablation_thinking.json

    # 2) 补跑失败题
    python scripts/eval_retry.py --predictions data/eval_predictions.ablation_thinking.json

    # 只补指定题 / 换更大的上限
    python scripts/eval_retry.py --predictions ... --ids 34 50 56 --max-tokens 8000

失败仍会保留 `error` 字段并打印原因，不会把坏结果写成正常结果。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

from ai.client import LLMClient  # noqa: E402
from ai.pipeline import diagnose  # noqa: E402

DEFAULT_PREDICTIONS = _ROOT / "data" / "eval_predictions.ablation_thinking.json"
DEFAULT_DATASET = _ROOT / "data" / "eval_dataset.json"


def load_env() -> None:
    """`.env` 里的变量补进 os.environ；已存在的环境变量优先（与 eval_script 一致）。"""
    env_file = _ROOT / ".env"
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


def build_client(timeout: float) -> LLMClient:
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    base_url = os.environ.get("LLM_BASE_URL", "").strip()
    model = os.environ.get("LLM_MODEL", "").strip()
    if not (api_key and base_url and model):
        raise SystemExit("未配置模型：请在仓库根 .env 填 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL。")
    json_mode = os.environ.get("LLM_JSON_MODE", "true").strip().lower() != "false"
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


class BoostedClient:
    """把调用方的 max_tokens 抬到下限以上，其余行为透传。

    只包一层而不改 `ai/pipeline`：生产默认值仍是 2000，评测需要更大的余量时
    由脚本显式决定，避免把评测口径混进生产代码。
    """

    def __init__(self, inner: LLMClient, floor: int) -> None:
        self._inner = inner
        self._floor = floor

    def complete_json(self, *, system: str, user: str, max_tokens: int = 1400, **kwargs: Any):
        return self._inner.complete_json(
            system=system, user=user, max_tokens=max(max_tokens, self._floor), **kwargs
        )

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="补跑评测缓存里失败的题")
    parser.add_argument("--predictions", type=Path, default=DEFAULT_PREDICTIONS)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--ids", type=int, nargs="*", default=None, help="只补这些题号，默认补所有 error 非空的题")
    parser.add_argument("--max-tokens", type=int, default=6000)
    parser.add_argument("--timeout", type=float, default=120.0)
    args = parser.parse_args()

    if not args.predictions.exists():
        raise SystemExit(f"找不到预测缓存 {args.predictions}，先跑 eval_script.py --run-model。")

    load_env()
    client = BoostedClient(build_client(args.timeout), args.max_tokens)

    dataset = load_json(args.dataset)
    items = dataset["items"] if isinstance(dataset, dict) else dataset
    by_id = {item["id"]: item for item in items}

    blob = load_json(args.predictions)
    rows = blob["items"] if isinstance(blob, dict) else blob
    targets = args.ids if args.ids is not None else [row["id"] for row in rows if row.get("error")]
    if not targets:
        print("缓存里没有失败题，无需补跑。")
        return 0

    print(f"补跑 {len(targets)} 题：{targets}（max_tokens≥{args.max_tokens}，超时 {args.timeout:.0f}s）")
    index = {row["id"]: position for position, row in enumerate(rows)}
    still_failed: list[int] = []
    for question_id in targets:
        item = by_id.get(question_id)
        if item is None:
            print(f"  id {question_id} 不在数据集里，跳过")
            continue
        try:
            result = diagnose.run(
                question=item["question"],
                answer=item["wrong_solution"],
                client=client,
                need_similar=False,
            )
            new_row = {
                "id": question_id,
                "error_type": result.verdict["error_type"],
                "knowledge_points": [point["code"] for point in result.knowledge_points],
            }
            print(f"  id {question_id}: {new_row['error_type']} {new_row['knowledge_points']}")
        except Exception as exc:  # noqa: BLE001 - 单题失败不能中断整批
            new_row = {"id": question_id, "error_type": None, "error": f"{type(exc).__name__}: {exc}"}
            still_failed.append(question_id)
            print(f"  id {question_id}: 仍失败 {type(exc).__name__}: {str(exc)[:120]}")
        rows[index[question_id]] = new_row

    if isinstance(blob, dict):
        blob["items"] = rows
    else:
        blob = rows
    args.predictions.write_text(json.dumps(blob, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    remaining = sum(1 for row in rows if row.get("error"))
    print(f"\n写回 {args.predictions}；剩余失败 {remaining} 题 {still_failed or ''}")
    return 0 if remaining == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
