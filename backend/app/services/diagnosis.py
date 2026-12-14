"""诊断服务。

两条路径二选一：
- 未配置 `LLM_API_KEY` → 假数据模式，返回契约示例，供前后端联调；
- 已配置 → 走 `ai/` 的真实 CoT + RAG 链路（见 ai/README.md）。

关于 fake_mode 的约定（重要）：
- `_demo_response()` 返回的一律是演示数据，所以它的 meta.fake_mode 恒为 True；
- 是否走演示数据只由「有没有密钥」决定，不由 PIPELINE_READY 决定。
  否则只要有人把 LLM_API_KEY 填上，演示数据就会带着 fake_mode=False 出街，
  团队会误以为真链路已经通了。
"""

import copy
import threading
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

from ai import LLMConfigError, LLMClient, run as run_ai_pipeline

# 真实链路已接通（M2，#15 / #16）。是否真的走模型由 `_run_pipeline()` 的
# 判定顺序决定：先看有没有密钥，再看链路是否就绪。
PIPELINE_READY = True

# 进程内复用一个 LLMClient（因此复用同一个 httpx 连接池，#99）：
# 每请求新建客户端意味着每次诊断都重付一次 DNS + TCP + TLS，
# 向跨境端点这一笔常是 100–300ms，而它全落在用户等结果的时间里。
# 配置一变（换模型 / 换端点 / 改超时）就换客户端，键里带上全部相关字段，
# 免得改完 .env 重启前还用着旧模型。
_llm_client: LLMClient | None = None
_llm_client_key: tuple[object, ...] | None = None
_llm_client_lock = threading.Lock()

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
    反过来写会导致 PIPELINE_READY 翻成 True 之后，没配 LLM_API_KEY 的机器
    也直接进 _real_pipeline，拿空密钥去调模型——报出来的是鉴权错，
    而不是「你还没配密钥」。（这条顺序在 #28 修过一次，合并 (#24) 时被覆盖，
    本 PR 一并恢复，并有用例锁住。）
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


def _build_llm_client() -> LLMClient:
    """按配置建客户端；配置不全时给「该填什么」而不是一个空指针。

    同一个配置只建一次，之后复用（连接池复用见模块顶部注释，#99）。
    """
    settings = get_settings()
    if not settings.llm_base_url.strip():
        raise LLMConfigError(
            "已配置 LLM_API_KEY，但缺少 LLM_BASE_URL。"
            "示例：LLM_BASE_URL=https://api.openai.com/v1（或你所用服务商的兼容端点）"
        )
    if settings.llm_model.strip() in {"", "stub"}:
        raise LLMConfigError(
            "已配置 LLM_API_KEY，但 LLM_MODEL 仍是默认值 stub；请在 .env 里填真实模型名。"
        )

    global _llm_client, _llm_client_key
    key: tuple[object, ...] = (
        settings.llm_base_url,
        settings.llm_model,
        settings.llm_api_key,
        float(settings.llm_timeout_seconds),
        settings.llm_json_mode,
        settings.llm_thinking_disabled,
    )
    with _llm_client_lock:
        if _llm_client is not None and _llm_client_key == key:
            return _llm_client
        if _llm_client is not None:
            # 配置变了，旧连接池没人再用，关掉免得泄漏 socket
            _llm_client.close()
        _llm_client = LLMClient(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            timeout=float(settings.llm_timeout_seconds),
            json_mode=settings.llm_json_mode,
            thinking_disabled=settings.llm_thinking_disabled,
        )
        _llm_client_key = key
        return _llm_client


def close_llm_client() -> None:
    """关掉进程内复用的连接池（lifespan 退出时调用）。"""
    global _llm_client, _llm_client_key
    with _llm_client_lock:
        if _llm_client is not None:
            _llm_client.close()
        _llm_client = None
        _llm_client_key = None


def _real_pipeline(req: DiagnoseRequest) -> DiagnoseResponse:
    """真实 CoT + RAG 链路：模型只做判断与讲解，标签与题目来自受控资源。

    具体实现见 `ai/pipeline/diagnose.py`；这里只负责
    「AI 结果 → 契约响应模型」的映射。
    """
    client = _build_llm_client()
    result = run_ai_pipeline(
        question=req.question.text,
        answer=req.student_answer.text,
        subject=req.question.subject,
        similar_count=req.options.similar_count,
        need_similar=req.options.need_similar_questions,
        client=client,
    )

    return DiagnoseResponse(
        request_id=req.request_id,
        diagnosis_id=new_diagnosis_id(),
        verdict=Verdict(**result.verdict),
        steps=[Step(**step) for step in result.steps],
        knowledge_points=[KnowledgePoint(**point) for point in result.knowledge_points],
        similar_questions=[SimilarQuestion(**item) for item in result.similar_questions],
        meta=Meta(
            model=result.model,
            latency_ms=0,
            rag_hit_count=result.rag_hit_count,
            prompt_version=result.prompt_version,
            created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
            # 真实链路产出，不是演示数据
            fake_mode=False,
        ),
    )


def _demo_response(req: DiagnoseRequest) -> DiagnoseResponse:
    """假数据模式的固定示例（#102）。

    这份内容**与用户提交的题目无关**，所以结论里必须自带声明：演示当天若密钥失效、
    服务退到假数据模式，台上不会出现「问什么题都说你漏了端点 x=4」却没有任何解释——
    那会被观众读成「模型根本没读题」。前端报告页同时也有一条横栏（DiagnosisReport.vue）。
    """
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
                "【演示模式·固定示例，与您提交的题目无关】"
                "第 3 步只比较了两个驻点、漏掉端点 x=4，最大值被算成 2（实际为 18）。"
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
