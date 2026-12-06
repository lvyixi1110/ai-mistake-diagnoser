"""`scripts/check_samples.py` 的行为测试。

两条用例对应评审 #40 时指出的两个缺陷：

1. 知识点交集率的分母曾是常数 3，导致「两人都只写 1 个知识点且完全相同」只报 33%，
   而标注规范 §6 恰恰鼓励「1 个够就写 1 个」；
2. `--compare` 只校验第一份文件，第二份缺字段会让比对直接 KeyError，
   标注的人对着 traceback 猜自己哪条写错了。
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import check_samples  # noqa: E402


def _record(rid: str = "calib-01", points: list[str] | None = None) -> dict:
    return {
        "id": rid,
        "source": {"name": "自编", "ref": "original"},
        "subject": "math",
        "topic": "高数",
        "question": {"text": "求 f(x)=x^2-2x+3 在 [-1,2] 上的最值。"},
        "student_answer": {"text": "对称轴 x=1，f(1)=2 是最小值；f(2)=3，所以最大值 3。"},
        "label": {
            "is_correct": False,
            "error_step_no": 2,
            "error_type": "logic_gap",
            "secondary_types": [],
            "knowledge_points": points or ["CALC-DERIV-EXTREMUM"],
            "step_total": 3,
        },
        "annotator": "tester",
        "annotated_at": "2026-12-06",
    }


def _write(path: Path, records: list[dict]) -> Path:
    path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
        encoding="utf-8",
    )
    return path


def _run(monkeypatch, capsys, *argv: str) -> tuple[int, str]:
    monkeypatch.setattr(sys, "argv", ["check_samples.py", *argv])
    code = check_samples.main()
    return code, capsys.readouterr().out


def test_single_identical_point_counts_as_full_agreement(tmp_path, monkeypatch, capsys):
    """两人各只写 1 个相同知识点，交集率应是 100%，不是 33%。"""
    a = _write(tmp_path / "a.jsonl", [_record()])
    b = _write(tmp_path / "b.jsonl", [_record()])

    code, out = _run(monkeypatch, capsys, str(a), "--compare", str(b))

    assert code == 0
    assert "知识点交集率：100%" in out


def test_intersection_uses_larger_side_as_denominator(tmp_path, monkeypatch, capsys):
    """一人写 2 个、另一人写 1 个（且该 1 个被包含），交集率应是 1/2，不是 1/3。"""
    a = _write(
        tmp_path / "a.jsonl",
        [_record(points=["CALC-DERIV-EXTREMUM", "CALC-CLOSED-INTERVAL"])],
    )
    b = _write(tmp_path / "b.jsonl", [_record(points=["CALC-DERIV-EXTREMUM"])])

    code, out = _run(monkeypatch, capsys, str(a), "--compare", str(b))

    assert code == 0
    assert "知识点交集率：50%" in out


def test_compare_reports_missing_field_instead_of_crashing(tmp_path, monkeypatch, capsys):
    """第二份文件缺 error_type 时，应指出文件名与缺的字段，而不是 KeyError。"""
    a = _write(tmp_path / "a.jsonl", [_record()])
    broken = _record()
    broken["label"].pop("error_type")
    b = _write(tmp_path / "b.jsonl", [broken])

    code, out = _run(monkeypatch, capsys, str(a), "--compare", str(b))

    assert code == 1
    assert "b.jsonl" in out
    assert "error_type" in out
