"""测试替身：不联网的模型客户端与预置响应。"""

from __future__ import annotations

VERDICT_WRONG = {
    "is_correct": False,
    "error_step_no": 3,
    "error_type": "logic_gap",
    "secondary_types": ["concept_confusion", "not_a_type"],
    "summary": "第 3 步只比较了驻点，漏掉端点 x=4，最大值算成 2（实际 18）。",
    "confidence": 0.9,
    "knowledge_points": [
        {"code": "CALC-DERIV-EXTREMUM", "name": "随便写", "confidence": 0.92},
        {"code": "", "name": "闭区间最值定理", "confidence": 0.71},
        {"code": "SOMETHING-NEW", "name": "端点取值讨论", "confidence": 0.4},
    ],
}

STEPS_WRONG = {
    "steps": [
        {
            "step_no": 1,
            "student_step": "f'(x)=3x^2-6x",
            "correct_step": "f'(x)=3x^2-6x",
            "status": "ok",
            "difference": None,
            "comment": "求导正确。",
        },
        {
            "step_no": 3,
            "student_step": "f(0)=2，f(2)=-2，最大值 2",
            "correct_step": "还要算端点：f(-1)=-2，f(4)=18",
            "status": "ok",  # 故意写错，验证会被强制纠正
            "difference": None,
            "comment": "端点也要代。",
        },
    ]
}

VERDICT_CORRECT = {
    "is_correct": True,
    "error_step_no": 4,  # 判对时应该被丢弃
    "error_type": "logic_gap",
    "secondary_types": ["logic_gap"],
    "summary": "四步都正确，最大 18、最小 -2。",
    "confidence": 0.88,
    "knowledge_points": [{"code": "CALC-CLOSED-INTERVAL", "name": "", "confidence": 0.8}],
}


class FakeClient:
    """按调用次序返回预置响应，并记录提示词，便于断言「先定位再教学」。"""

    model = "fake-model"

    def __init__(self, *responses: dict) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[str, str]] = []
        self.last_usage = {"total_tokens": 42}

    def complete_json(self, *, system: str, user: str, max_tokens: int = 1400) -> dict:
        self.calls.append((system, user))
        if not self._responses:
            raise AssertionError("FakeClient 收到的调用次数超出预期")
        return self._responses.pop(0)