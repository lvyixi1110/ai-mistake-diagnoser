"""锁住报告里的知识点 / 相似题指标：数字必须由 `scripts/eval_kp_metrics.py` 复算得出。

报告 §1、§3.4、§4.2 的三行数字如果和预测缓存对不上，这里先红，避免「报告写一套、
缓存是另一套」。全部离线（词表 + 题库 + 预测缓存），不调模型、不花钱。
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "eval_kp_metrics.py"


def _metrics(predictions: str) -> dict:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--predictions", predictions, "--json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(result.stdout)


def test_v022_metrics_match_report():
    metrics = _metrics("data/eval_predictions.flash_v022.json")
    assert metrics["model"] == "deepseek-flash"
    assert metrics["prompt_version"] == "v0.2.2"
    assert metrics["denominator"] == 50
    assert metrics["failed"] == []
    assert metrics["unmapped"] == []

    assert metrics["primary_exact"]["hit"] == 40
    assert metrics["primary_with_parent"]["hit"] == 47
    assert metrics["top3_exact"]["hit"] == 48
    assert metrics["top3_with_parent"]["hit"] == 49

    similar = metrics["similar"]
    assert similar["avg"] == 2.22
    assert similar["full"] == 37
    assert len(similar["zero"]) == 13
    # 零覆盖必须全部落在题库没有题的上位考点，出现别的 code 说明是检索退化而非题库缺口
    assert set(similar["zero_by_code"]) == {
        "CALC-SERIES",
        "CALC-MULTIVAR",
        "CALC-ODE",
        "CALC-IMPROPER",
        "MATH-FUNC",
        "MATH-INEQ",
        "MATH-PROOF",
    }

    assert metrics["error_type"]["hit"] == 32
    assert metrics["error_type"]["total"] == 41
    assert metrics["false_alarm"] == {"hit": 1, "total": 9}
    assert metrics["missed"] == {"hit": 0, "total": 41}


def test_v021_flash_metrics_stay_reproducible():
    """§6 变更记录里 v0.2.1 + flash = 56.10% 那行要能复算，缓存不能被覆盖。"""
    metrics = _metrics("data/eval_predictions.flash.json")
    assert metrics["prompt_version"] == "v0.2.1"
    assert metrics["error_type"]["hit"] == 23
    assert metrics["error_type"]["total"] == 41
    assert metrics["similar"]["avg"] == 2.28
    assert metrics["similar"]["full"] == 38


def test_nothink_baseline_matches_report():
    """交付口径（关闭思考链）：§1 的数字必须和缓存一致，50/50 无失败。"""
    metrics = _metrics("data/eval_predictions.flash_v022_nothink.json")
    assert metrics["denominator"] == 50
    assert metrics["failed"] == []
    assert metrics["primary_exact"]["hit"] == 39
    assert metrics["primary_with_parent"]["hit"] == 46
    assert metrics["top3_exact"]["hit"] == 49
    assert metrics["top3_with_parent"]["hit"] == 49
    assert metrics["similar"]["avg"] == 2.28
    assert metrics["similar"]["full"] == 38
    assert len(metrics["similar"]["zero"]) == 12
    assert metrics["error_type"]["hit"] == 30
    assert metrics["error_type"]["total"] == 41
    assert metrics["false_alarm"] == {"hit": 2, "total": 9}
    assert metrics["missed"] == {"hit": 1, "total": 41}
    assert metrics["binary_correct"] == {"hit": 47, "total": 50}
