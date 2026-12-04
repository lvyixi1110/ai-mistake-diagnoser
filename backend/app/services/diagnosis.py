"""诊断服务。

当前实现为「假数据模式」：严格按 docs/api-contract.md 的示例结构返回固定结果，
用于打通前后端链路。真实 CoT + RAG 链路由 AI 负责人在 `_real_pipeline()` 内实现，
外层接口与响应结构不需要改动。

关于 fake_mode 的约定（重要）：
- `_demo_response()` 返回的一律是演示数据，所以它的 meta.fake_mode 恒为 True；
- 是否走演示数据，由 PIPELINE_READY + 是否配置密钥共同决定，**不**由「有没有 Key」单独决定。
  否则只要有人把 LLM_API_KEY 填上，演示数据就会带着 fake_mode=False 出街，
  团队会误以为真链路已经通了。
"""

import copy
import time
import uuid
from datetime import datetime

from app.core.config import get_settings
from app.core.errors import PipelineNotReadyError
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

# M2 接入真实链路后改为 True。在此之前，配了密钥也不会走模型，
# 而是明确返回 501 —— 见 `_run_pipeline()`。
PIPELINE_READY = False

# 契约 §3 中的示例题：f(x)=x^3-3x^2+2 在 [-1,4] 上的最值，学生漏掉了端点 x=4。
# 订正：f'(x)=0 → x=0,2；f(0)=2，f(2)=-2，f(-1)=-2，f(4)=18 → 最大值 18、最小值 -2。
# 示例必须是一道「学生真的做错了」的题，否则演示会自相矛盾。
_DEMO_STEPS = [
    Step(
        step_no=1,
        student_step="f'(x)=3x^2-6x",
        correct_step="f'(x)=3x^2-6x",
        status="ok",
        difference=None,
        comment="求导正确。",
    ),
    Step(
        step_no=2,
        student_step="令 f'(x)=0，得 x=0 或 x=2（均在 [-1,4] 内）",
        correct_step="令 f'(x)=0，得 x=0 或 x=2（均在 [-1,4] 内）",
        status="ok",
        difference=None,
        comment="驻点求解正确，且确认了两个驻点都落在区间内。",
    ),
    Step(
        step_no=3,
        student_step="f(0)=2，f(2)=-2，故最大值 2、最小值 -2",
        correct_step="闭区间上求最值需比较驻点与端点：f(0)=2，f(2)=-2，f(-1)=-2，f(4)=18",
        status="error",
        difference="漏掉区间端点 x=4 处的函数值 f(4)=18，只比较了两个驻点。",
        comment=(
            "连续函数在闭区间上的最值一定在驻点或端点处取得。"
            "本题最大值在端点 x=4 取到，漏掉端点会把最大值算成 2。"
        ),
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
        text="求 f(x)=x^3-6x^2+9x 在区间 [0,4] 上的最大值与最小值。",
        knowledge_point="CALC-CLOSED-INTERVAL",
        difficulty="hard",
    ),
]


def new_diagnosis_id() -> str:
    return "dg_%s_%s" % (datetime.now().strftime("%Y%m%d"), uuid.uuid4().hex[:6])


def _run_pipeline(req: DiagnoseRequest) -> DiagnoseResponse:
    """诊断链路入口：演示数据 / 真实链路 / 明确失败，三选一，不允许第四种。

    判定顺序很重要：**先看有没有密钥，再看链路是否就绪**。
    反过来写（先判 PIPELINE_READY）会导致 M2 把开关翻成 True 之后，没配 LLM_API_KEY
    的机器也直接进 _real_pipeline，用空密钥去调模型——报的是模型的鉴权错，
    而不是「你还没配密钥」。

    约定：
    - 必须先产出 verdict.error_step_no 与 verdict.error_type，再生成讲解；
    - knowledge_points 的 code 必须来自知识点词表，未命中返回 UNMAPPED。
    """
    if get_settings().use_fake_data:
        # 没有密钥 → 演示模式，meta.fake_mode=True，前端会挂黄条提示
        return _demo_response(req)

    if not PIPELINE_READY:
        # 有密钥但链路没接 → 明确失败。这里绝不能落到 _demo_response，
        # 否则演示数据会带着 fake_mode=False 出街，被当成真实诊断验收。
        raise PipelineNotReadyError(
            "已配置 LLM_API_KEY，但真实诊断链路尚未接入（PIPELINE_READY=False）"
        )

    return _real_pipeline(req)


def _real_pipeline(req: DiagnoseRequest) -> DiagnoseResponse:
    """真实 CoT + RAG 链路（M2 实现点，见 Issue #15 / #16）。

    实现步骤建议：
    1. 先让模型产出 {error_step_no, error_type, secondary_types}，此步禁止输出完整答案；
    2. 再要求逐步骤对比，产出 steps[]；
    3. 知识点 code 从 docs/knowledge-points.md 词表映射，未命中填 UNMAPPED；
    4. 相似题只出题干，answer_available 恒为 False。
    """
    raise PipelineNotReadyError("真实诊断链路尚未实现（M2，见 Issue #15）")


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
            secondary_types=[],
            summary=(
                "前两步求导与驻点计算正确，第 3 步只比较了两个驻点、漏掉端点 x=4，"
                "最大值被算成 2（实际为 18）。"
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
            # 这里恒为 True：本函数产出的就是演示数据，与「有没有配密钥」无关
            fake_mode=True,
        ),
    )


def diagnose(req: DiagnoseRequest) -> DiagnoseResponse:
    started = time.perf_counter()
    result = _run_pipeline(req)
    result.meta.latency_ms = int((time.perf_counter() - started) * 1000)
    return result
