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
    """--limit 必须写到「另一份」文件，绝不写默认基线缓存。

    这里**故意不硬编码文件名**：基线缓存换过名字（#96），若把名字钉死，
    每次换基线都要顺手改测试，而漏改的表现就是这条红——它测的本来是
    「写到别处」这件事，不是「写到哪个名字」。
    """
    path = eval_script.DEFAULT_PREDICTIONS
    limited = eval_script.limit_output_path(path, 5)

    assert limited != path, "--limit 不能写默认基线缓存，否则 5 条会盖掉 50 条"
    assert limited.parent == path.parent, "试水缓存应与基线缓存同目录"
    assert limited.name.startswith(path.stem) and limited.name.endswith(".limit5.json")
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


def _calibration():
    """6 道校准集：5 道错解 + 1 道全对样本（#91 补的 calib-06）。"""
    return [
        {"id": "calib-01",
         "label": {"is_correct": False, "error_type": "logic_gap", "knowledge_points": ["CALC-CLOSED-INTERVAL"]}},
        {"id": "calib-02",
         "label": {"is_correct": False, "error_type": "formula_misuse", "knowledge_points": ["ALG-DETERMINANT"]}},
        {"id": "calib-03",
         "label": {"is_correct": False, "error_type": "concept_confusion", "knowledge_points": ["PROB-BAYES"]}},
        {"id": "calib-04",
         "label": {"is_correct": False, "error_type": "calculation_slip", "knowledge_points": ["CALC-DERIV-EXTREMUM"]}},
        {"id": "calib-05",
         "label": {"is_correct": False, "error_type": "misreading", "knowledge_points": ["CALC-DERIV-EXTREMUM"]}},
        {"id": "calib-06",
         "label": {"is_correct": True, "error_type": None, "knowledge_points": ["CALC-LIMIT-EQUIV"]}},
    ]


def test_report_calibration_excludes_unrun_from_denominators(capsys):
    """缓存里没有的题（calib-06 未跑模型）不能算调用失败，也不能进分母。

    否则一加新样本，旧指标就从 5/5 变成 5/6，读者会以为模型退步了。
    """
    predictions = [
        {"id": "calib-01", "error_type": "logic_gap", "knowledge_points": ["CALC-CLOSED-INTERVAL"],
         "similar": [{"text": "a"}, {"text": "b"}, {"text": "c"}]},
        {"id": "calib-02", "error_type": "formula_misuse", "knowledge_points": ["ALG-DETERMINANT"],
         "similar": [{"text": "a"}, {"text": "b"}, {"text": "c"}]},
        {"id": "calib-03", "error_type": "concept_confusion", "knowledge_points": ["PROB-BAYES"],
         "similar": [{"text": "a"}, {"text": "b"}, {"text": "c"}]},
        {"id": "calib-04", "error_type": "calculation_slip", "knowledge_points": ["CALC-DERIV-EXTREMUM"],
         "similar": [{"text": "a"}, {"text": "b"}, {"text": "c"}]},
        {"id": "calib-05", "error_type": "misreading", "knowledge_points": ["CALC-DERIV-EXTREMUM"],
         "similar": [{"text": "a"}, {"text": "b"}, {"text": "c"}]},
    ]

    eval_script.report_calibration(_calibration(), predictions, "stub")
    out = capsys.readouterr().out

    assert "未运行: 1 题（缓存里没有，不计入下面任何分母）" in out
    assert "调用失败: " not in out
    assert "错因辨别一致率: 5/5 = 100.00%" in out
    assert "primary 知识点一致率: 5/5 = 100.00%" in out
    assert "满 3 道的题 5/5" in out
    assert "calib-06未运行" in out.replace("  ", "")


def test_report_calibration_still_separates_call_failure(capsys):
    """缓存里有这条但报了错，仍是「调用失败」，与「未运行」不混。"""
    predictions = [
        {"id": "calib-01", "error": "timeout"},
        {"id": "calib-02", "error_type": "formula_misuse", "knowledge_points": ["ALG-DETERMINANT"], "similar": []},
    ]

    eval_script.report_calibration(_calibration(), predictions, "stub")
    out = capsys.readouterr().out

    assert "调用失败: 1 题" in out
    assert "未运行: 4 题" in out
    assert "错因辨别一致率: 1/1 = 100.00%" in out


def _five_wrong_predictions() -> list[dict]:
    return [
        {"id": "calib-01", "is_correct": False, "error_type": "logic_gap",
         "knowledge_points": ["CALC-CLOSED-INTERVAL"], "similar": [{"text": "a"}] * 3},
        {"id": "calib-02", "is_correct": False, "error_type": "formula_misuse",
         "knowledge_points": ["ALG-DETERMINANT"], "similar": [{"text": "a"}] * 3},
        {"id": "calib-03", "is_correct": False, "error_type": "concept_confusion",
         "knowledge_points": ["PROB-BAYES"], "similar": [{"text": "a"}] * 3},
        {"id": "calib-04", "is_correct": False, "error_type": "calculation_slip",
         "knowledge_points": ["CALC-DERIV-EXTREMUM"], "similar": [{"text": "a"}] * 3},
        {"id": "calib-05", "is_correct": False, "error_type": "misreading",
         "knowledge_points": ["CALC-DERIV-EXTREMUM"], "similar": [{"text": "a"}] * 3},
    ]


def test_report_calibration_keeps_correct_sample_out_of_denominators(capsys):
    """6 条都跑过时，全对样本（gold `is_correct=true`）不能进错因/知识点分母。

    `calib-06` 的 gold `error_type` 是 `None`，预测 `None` 会算「错因一致」——
    等于用「两边都没错因」蹭一个命中。README 的口径是「错因分母仍是 5 道错解、
    全对样本单独看一条」，这里把它锁住。
    """
    predictions = _five_wrong_predictions() + [
        {"id": "calib-06", "is_correct": True, "error_type": None,
         "knowledge_points": ["CALC-LIMIT-EQUIV"], "similar": [{"text": "a"}] * 3},
    ]

    eval_script.report_calibration(_calibration(), predictions, "stub")
    out = capsys.readouterr().out

    assert "错因辨别一致率: 5/5 = 100.00%" in out
    assert "primary 知识点一致率: 5/5 = 100.00%" in out
    assert "满 3 道的题 5/5" in out
    assert "6/6" not in out
    assert "全对样本判对: 1/1" in out


def test_report_calibration_flags_correct_sample_misjudged(capsys):
    """全对样本被判成错题时，要单列「判错」，但同样不进错因分母。"""
    predictions = _five_wrong_predictions() + [
        {"id": "calib-06", "is_correct": False, "error_type": "logic_gap",
         "knowledge_points": ["CALC-LIMIT-EQUIV"], "similar": [{"text": "a"}] * 3},
    ]

    eval_script.report_calibration(_calibration(), predictions, "stub")
    out = capsys.readouterr().out

    assert "全对样本判对: 0/1" in out
    assert "错因辨别一致率: 5/5 = 100.00%" in out
    assert "6/6" not in out

