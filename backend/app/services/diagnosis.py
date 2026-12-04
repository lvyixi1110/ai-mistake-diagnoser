"""诊断服务。

当前实现为「假数据模式」：严格按 docs/api-contract.md 的示例结构返回固定结果，
用于打通前后端链路。真实 CoT + RAG 链路由 AI 负责人在 `_run_pipeline()` 内替换，
外层接口与响应结构不需要改动。
"""

import copy
import time
import uuid
from datetime import datetime

from app.core.config import get_settings
from app.schemas.diagnosis import (
    DiagnoseRequest,
    DiagnoseResponse,
    ErrorType,
    KnowledgePoint,
    Meta,
    SimilarQuestion,
    Step,
    Verdict,
)

# 契约 §3 中的示例题：漏掉闭区间端点
_DEMO_STEPS = [
    Step(
        step_no=1,
        student_step="f'(x)=3x^2-3",
        correct_step="f'(x)=3x^2-3",
        status="ok",
        difference=None,
        comment="求导正确。",
    ),
    Step(
        step_no=2,
        student_step="令 f'(x)=0，得 x=1 或 x=-1",
        correct_step="令 f'(x)=0，得 x=1 或 x=-1（均在 [-2,2] 内）",
        status="ok",
        difference=None,
        comment="驻点求解正确。",
    ),
    Step(
        step_no=3,
        student_step="f(1)=-2，f(-1)=2，故最大值 2、最小值 -2",
        correct_step="闭区间上求最值需比较驻点与端点：f(1)=-2，f(-1)=2，f(2)=2，f(-2)=-2",
        status="error",
        difference="漏掉区间端点 x=±2 处的函数值，只比较了驻点。",
        comment="连续函数在闭区间上的最值一定在驻点或端点处取得，这里属于分类讨论不完整。",
    ),
]

_DEMO_KNOWLEDGE_POINTS = [
    KnowledgePoint(code="CALC-DERIV-EXTREMUM", name="导数与函数最值", confidence=0.93, role="primary"),
    KnowledgePoint(code="CALC-CLOSED-INTERVAL", name="闭区间最值定理", confidence=0.88, role="secondary"),
]

_DEMO_SIMILAR = [
    SimilarQuestion(
        text="求 f(x)=x^3-12x 在区间 [-3,3] 上的最大值与最小值。",
        knowledge_point="CALC-DERIV-EXTREMUM",
        difficulty="medium",
    ),
    SimilarQuestion(
        text="求 f(x)=x^2-4x+1 在区间 [0,3] 上的最大值与最小值。",
        knowledge_point="CALC-CLOSED-INTERVAL",
        difficulty="easy",
    ),
    SimilarQuestion(
        text="已知 f(x)=x^3-3x^2+2，求其在 [-1,4] 上的值域。",
        knowledge_point="CALC-DERIV-EXTREMUM",
        difficulty="hard",
    ),
]


def new_diagnosis_id() -> str:
    return "dg_%s_%s" % (datetime.now().strftime("%Y%m%d"), uuid.uuid4().hex[:6])


def _run_pipeline(req: DiagnoseRequest) -> DiagnoseResponse:
    """真实诊断链路入口（M2 由 AI 侧实现）。

    约定：
    - 必须先产出 verdict.error_step_no 与 verdict.error_type，再生成讲解；
    - knowledge_points 的 code 必须来自知识点词表，未命中返回 UNMAPPED。
    在实现之前，这里返回契约示例数据。
    """
    return _demo_response(req)


def _demo_response(req: DiagnoseRequest) -> DiagnoseResponse:
    settings = get_settings()
    similar: list[SimilarQuestion] = []
    if req.options.need_similar_questions:
        similar = copy.deepcopy(_DEMO_SIMILAR[: req.options.similar_count])

    return DiagnoseResponse(
        request_id=req.request_id,
        diagnosis_id=new_diagnosis_id(),
        verdict=Verdict(
            is_correct=False,
            error_step_no=3,
            error_type=ErrorType.logic_gap,
            secondary_types=[ErrorType.concept_confusion],
            summary=(
                "前两步求导与驻点计算正确，第 3 步只代入了两个驻点，"
                "漏掉区间端点，导致最值判断失效。"
            ),
        ),
        steps=copy.deepcopy(_DEMO_STEPS),
        knowledge_points=copy.deepcopy(_DEMO_KNOWLEDGE_POINTS),
        similar_questions=similar,
        meta=Meta(
            model=settings.llm_model,
            latency_ms=0,
            rag_hit_count=4,
            prompt_version=settings.prompt_version,
            created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
            fake_mode=settings.use_fake_data,
        ),
    )


def diagnose(req: DiagnoseRequest) -> DiagnoseResponse:
    started = time.perf_counter()
    result = _run_pipeline(req)
    result.meta.latency_ms = int((time.perf_counter() - started) * 1000)
    return result
