"""check_doc_numbers.py 的直测：它自己坏了，README 就失去唯一的自动校验（#101）。

只测解析与判定逻辑，不起子进程——真正的实测值来自 pytest 与 eval_kp_metrics，
那两件事由 CI 里的脚本本体负责。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load():
    spec = importlib.util.spec_from_file_location(
        "check_doc_numbers", ROOT / "scripts" / "check_doc_numbers.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load()

PER_FILE = {"tests/a.py": 3, "tests/b.py": 2}
TOTAL, PASSED, SKIPPED = 5, 4, 1

GOOD = [
    "├── tests/                 # 单元测试与用例（5 个）",
    "当前共 **5 个用例（4 passed / 1 skipped）**：`a` 3、`b` 2。",
    "> 5 个用例全绿（4 passed / 1 skipped）。",
]
LINES = list(enumerate(GOOD, start=1))


def _check(lines=LINES, per_file=PER_FILE, total=TOTAL, passed=PASSED, skipped=SKIPPED):
    return checker.check_tests(lines, per_file, total, passed, skipped)


def test_good_readme_passes():
    assert _check() == []


def test_wrong_tree_count_is_flagged():
    lines = [(1, "├── tests/     # 单元测试与用例（99 个）")]
    problems = _check(lines)
    assert any("目录树写 99" in p for p in problems)


def test_wrong_per_file_count_is_flagged():
    lines = [(1, "当前共 **5 个用例（4 passed / 1 skipped）**：`a` 2、`b` 2。")]
    problems = _check(lines)
    assert any("tests/a.py 写 2，实测 3" in p for p in problems)


def test_missing_file_in_breakdown_is_flagged():
    lines = [(1, "当前共 **5 个用例（4 passed / 1 skipped）**：`a` 3、`c` 2。")]
    problems = _check(lines)
    assert any("漏了" in p and "tests/b.py" in p for p in problems)


def test_breakdown_sum_must_equal_total():
    # 合计写 6，但两项相加只有 5
    lines = [(1, "当前共 **6 个用例（4 passed / 1 skipped）**：`a` 3、`b` 2。")]
    problems = _check(lines)
    assert any("分项相加 5 ≠ 合计 6" in p for p in problems)


def test_snapshot_line_is_checked():
    lines = [(3, "> 9 个用例全绿（9 passed / 0 skipped）。")]
    problems = _check(lines)
    assert any("快照写 9 个全绿" in p for p in problems)


def test_passed_plus_skipped_must_equal_collected():
    problems = _check(total=6, passed=4, skipped=1)
    assert any("实测自相矛盾" in p for p in problems)


METRICS = {
    "错因一致率": "30/41 = 73.17%",
    "误报率": "2/9 = 22.22%",
    "漏报": "1/41",
    "对错准确率": "47/50 = 94.00%",
    "primary 精确": "39/50 = 78.00%",
    "primary 含上位": "46/50 = 92.00%",
    "Top-3 精确": "49/50 = 98.00%",
    "相似题平均": "3.00 道",
    "满 3 道": "50/50",
    "零覆盖数": "0",
    "题数": "50",
    "UNMAPPED": "0/50",
    "题库道数": "57",
}

METRIC_TEXT = (
    "> **真实基线**：错因 30/41 = 73.17%；误报 2/9 = 22.22%；漏报 1/41；"
    "对错 47/50 = 94.00%；primary 39/50 = 78.00%（含上位 46/50 = 92.00%）、"
    "Top-3 49/50 = 98.00%、`UNMAPPED` 0/50；相似题平均 3.00 道、满 3 道 50/50、"
    "零覆盖 0/50（题库补至 57 道）。"
)


def _metrics_check(text: str, metrics=None):
    return checker.check_metrics(list(enumerate(text.splitlines(), start=1)), metrics or METRICS)


def test_metrics_good_text_passes():
    assert _metrics_check(METRIC_TEXT) == []


def test_metric_drift_is_flagged():
    problems = _metrics_check(METRIC_TEXT.replace("错因 30/41 = 73.17%", "错因 32/41 = 78.05%"))
    assert any("73.17%" in p for p in problems)


def test_baseline_line_must_carry_four_metrics():
    problems = _metrics_check(METRIC_TEXT.replace("对错 47/50 = 94.00%；", ""))
    assert any("基线那一行" in p for p in problems)


def test_arithmetic_inconsistency_is_flagged():
    # 32/41 与 73.17% 各自都能单独成立，但对不上——单纯抄错会被这条抓住
    problems = _metrics_check(METRIC_TEXT.replace("错因 30/41 = 73.17%", "错因 32/41 = 73.17%"))
    assert any("算不平" in p for p in problems)


def test_integer_percent_style_is_not_flagged():
    problems = _metrics_check(METRIC_TEXT.replace("满 3 道 50/50", "满 3 道 50/50 = 100%"))
    assert problems == []


def test_question_bank_count_drift_is_flagged():
    problems = _metrics_check(METRIC_TEXT.replace("题库补至 57 道", "题库补至 55 道"))
    assert any("题库 55 道" in p for p in problems)


@pytest.mark.parametrize(
    "anchor",
    [
        "单元测试与用例（",
        "个用例（",
        "个用例全绿（",
        "真实基线",
        "题库",
    ],
)
def test_real_readme_keeps_the_anchor_lines(anchor):
    """README 的格式变了的话脚本会默默一条都查不到——所以锚点本身也要钉住。"""
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert anchor in text
