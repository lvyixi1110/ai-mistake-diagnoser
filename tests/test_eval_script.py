"""eval_script 的统计口径与缓存保护。

覆盖两个踩过坑的回归点：
1. --limit 试水时未跑的题不能计入分母，也不能说成「调用失败」；
2. 更少的预测不能覆盖已有的整轮基线缓存。
"""

import json

import eval_script


def _items():
    return [
        {"id": 1, "is_correct": False, "error_type": "公式误用"},
        {"id": 2, "is_correct": False, "error_type": "计算笔误"},
        {"id": 3, "is_correct": True, "error_type": None},
    ]


def test_report_partial_run_excludes_unrun_items(capsys):
    predictions = [
        {"id": 1, "error_type": "formula_misuse"},
        {"id": 2, "error_type": "logic_gap"},
    ]

    eval_script.report_agreement(_items(), predictions, "stub")
    out = capsys.readouterr().out

    assert "有效预测: 2/3 题（本次未跑 1 题，不计入分母）" in out
    assert "错因辨别一致率（2 道错题）: 1/2 = 50.00%" in out
    assert "全对样本误报率（0 道）: 0/0" in out
    assert "对错判断准确率: 2/2 = 100.00%" in out


def test_report_counts_call_failure_separately(capsys):
    predictions = [
        {"id": 1, "error_type": "formula_misuse"},
        {"id": 2, "error": "timeout"},
    ]

    eval_script.report_agreement(_items(), predictions, "stub")
    out = capsys.readouterr().out

    assert "本次未跑 1 题" in out
    assert "调用失败 1 题" in out
    assert "错因辨别一致率（1 道错题）: 1/1 = 100.00%" in out


def test_limit_uses_separate_cache_file():
    path = eval_script.DEFAULT_PREDICTIONS
    assert eval_script.limit_output_path(path, 5) == path.with_name("eval_predictions.limit5.json")
    assert eval_script.limit_output_path(path, None) == path


def test_save_predictions_refuses_to_shrink_cache(tmp_path, capsys):
    target = tmp_path / "preds.json"
    full = [{"id": i, "error_type": "logic_gap"} for i in range(1, 6)]
    assert eval_script.save_predictions(full, target, "stub")
    before = target.read_text(encoding="utf-8")

    assert not eval_script.save_predictions(full[:2], target, "stub")
    assert target.read_text(encoding="utf-8") == before
    assert "拒绝覆盖" in capsys.readouterr().out


def test_save_predictions_allows_same_size_overwrite(tmp_path):
    target = tmp_path / "preds.json"
    full = [{"id": i, "error_type": "logic_gap"} for i in range(1, 6)]
    eval_script.save_predictions(full, target, "stub")

    updated = [{"id": i, "error_type": "formula_misuse"} for i in range(1, 6)]
    assert eval_script.save_predictions(updated, target, "stub")
    assert json.loads(target.read_text(encoding="utf-8"))["items"] == updated


def test_build_client_reads_thinking_and_timeout(monkeypatch):
    """评测口径要能对齐生产：漏传这两个参数会让评测开着思考链、生产关着（#72）。"""
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("LLM_MODEL", "deepseek-flash")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "60")
    monkeypatch.setenv("LLM_THINKING_DISABLED", "true")

    client = eval_script.build_client()

    assert client.timeout == 60.0
    assert client.thinking_disabled is True


def test_build_client_defaults_keep_old_behavior(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("LLM_MODEL", "deepseek-flash")
    monkeypatch.delenv("LLM_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("LLM_THINKING_DISABLED", raising=False)

    client = eval_script.build_client()

    assert client.timeout == 30.0
    assert client.thinking_disabled is False
