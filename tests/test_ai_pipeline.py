"""AI 链路单测：不联网、不花钱，全部用 FakeClient / MockTransport。"""

import json

import httpx
import pytest

from ai import prompts
from ai.client import LLMClient
from ai.errors import (
    LLMError,
    LLMFormatError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMTruncatedError,
)
from ai.pipeline import run
from ai.rag import QuestionBank, load_vocab
from ai.schema import normalize_verdict
from fakes import STEPS_WRONG, VERDICT_CORRECT, VERDICT_WRONG, FakeClient


@pytest.fixture(scope="module")
def bank() -> QuestionBank:
    return QuestionBank.load()


def test_wrong_answer_produces_contract_shaped_result(bank):
    client = FakeClient(VERDICT_WRONG, STEPS_WRONG)
    result = run(
        question="求 f(x)=x^3-3x^2+2 在 [-1,4] 上的最大值与最小值。",
        answer="f'(x)=3x^2-6x，令其为 0 得 x=0,2；f(0)=2，f(2)=-2，故最大 2 最小 -2。",
        client=client,
        bank=bank,
    )

    assert result.verdict["is_correct"] is False
    assert result.verdict["error_type"] == "logic_gap"
    # 非法次因被过滤，重复的不会重复计数
    assert result.verdict["secondary_types"] == ["concept_confusion"]
    assert len(client.calls) == 2, "判错时必须先定位再生成 steps"

    # steps：排序 + 首个出错步骤被强制标成 error
    assert [step["step_no"] for step in result.steps] == [1, 3]
    assert result.steps[1]["status"] == "error"
    assert result.steps[1]["difference"]

    # 知识点：code 以词表为准，中文名反查成功，未收录的落 UNMAPPED
    codes = [point["code"] for point in result.knowledge_points]
    assert codes[0] == "CALC-DERIV-EXTREMUM"
    assert result.knowledge_points[0]["name"] == "导数与函数最值"
    assert "CALC-CLOSED-INTERVAL" in codes
    assert codes[-1] == "UNMAPPED"
    assert [p["role"] for p in result.knowledge_points] == ["primary"] + ["secondary"] * (
        len(codes) - 1
    )
    assert len(codes) <= 3

    # 相似题来自题库，且一定不是原题
    assert result.similar_questions
    assert all(item["answer_available"] is False for item in result.similar_questions)
    assert all(
        "x^3-3x^2+2" not in item["text"] for item in result.similar_questions
    )
    assert result.rag_hit_count == len(result.similar_questions)
    assert result.prompt_version == prompts.PROMPT_VERSION


def test_bank_is_loaded_before_model_calls(monkeypatch):
    """题库坏时应在调模型之前失败，不花冤枉钱（#68）。"""
    import ai.pipeline.diagnose as pipeline
    from ai.errors import RAGUnavailableError

    def boom():
        raise RAGUnavailableError("题库文件不存在")

    monkeypatch.setattr(pipeline, "load_bank", boom)
    client = FakeClient(VERDICT_WRONG, STEPS_WRONG)
    with pytest.raises(RAGUnavailableError):
        run(question="题", answer="答", client=client)
    assert client.calls == [], "题库不可用时不应先调用模型"


def test_bank_is_not_loaded_when_similar_not_needed(monkeypatch):
    import ai.pipeline.diagnose as pipeline

    def boom():
        raise AssertionError("need_similar=False 不应加载题库")

    monkeypatch.setattr(pipeline, "load_bank", boom)
    client = FakeClient(VERDICT_CORRECT)
    result = run(question="题", answer="答", client=client, need_similar=False)
    assert result.similar_questions == []


def test_client_defaults_to_deterministic_temperature():
    client = LLMClient(base_url="https://example.com/v1", api_key="test", model="test")
    assert client.temperature == 0.0


def test_correct_answer_skips_step_generation(bank):
    client = FakeClient(VERDICT_CORRECT)
    result = run(question="求最值。", answer="全部算完，最大 18 最小 -2。", client=client, bank=bank)

    assert len(client.calls) == 1, "判对时不应再请求 steps"
    assert result.verdict["error_step_no"] is None
    assert result.verdict["error_type"] is None
    assert result.verdict["secondary_types"] == []
    assert result.steps == []


def test_steps_missing_error_step_is_rejected(bank):
    no_target = {"steps": [dict(STEPS_WRONG["steps"][0])]}
    with pytest.raises(LLMFormatError):
        run(question="题", answer="答", client=FakeClient(VERDICT_WRONG, no_target), bank=bank)


def test_unknown_error_type_is_rejected(bank):
    bad = dict(VERDICT_WRONG, error_type="老师觉得你错了")
    with pytest.raises(LLMFormatError):
        run(question="题", answer="答", client=FakeClient(bad), bank=bank)


def test_bank_excludes_original_question_and_respects_k(bank):
    question = "求 f(x)=x^3-12x 在区间 [-3,3] 上的最大值与最小值。"
    hits = bank.search(knowledge_points=["CALC-DERIV-EXTREMUM"], exclude_text=question, k=2)
    assert 0 < len(hits) <= 2
    assert all(hit["text"] != question for hit in hits)


def test_bank_only_crosses_kp_for_near_identical_text():
    bank = QuestionBank(
        [
            {"text": "求 f(x)=x^3-3x^2+2 的极值。", "knowledge_point": "CALC-DERIV-EXTREMUM"},
            {"text": "求 f(x)=x^3-3x^2+3 的极值。", "knowledge_point": "CALC-CLOSED-INTERVAL"},
            {"text": "求极限 lim(x→0) (1-cos x)/x^2。", "knowledge_point": "CALC-LIMIT-EQUIV"},
        ]
    )
    hits = bank.search(
        knowledge_points=["CALC-DERIV-EXTREMUM"],
        exclude_text="求 f(x)=x^3-3x^2+2 的极值。",
        k=3,
    )
    codes = {hit["knowledge_point"] for hit in hits}
    # 题干近乎相同 → 跨考点也召回
    assert "CALC-CLOSED-INTERVAL" in codes
    # 只是模板词相似（求极限 / lim / x→）→ 不召回
    assert "CALC-LIMIT-EQUIV" not in codes


def test_vocab_prompt_lists_every_code():
    vocab = load_vocab()
    text = prompts.user("verdict", question="q", answer="a", subject="数学", vocab="x")
    assert "{{" not in text
    assert "CALC-CLOSED-INTERVAL" in "".join(
        f"{entry['code']} {entry['name']}" for entry in vocab.values()
    )


# ---------- 客户端 ----------


def _client(handler) -> LLMClient:
    return LLMClient(
        base_url="http://stub/v1",
        api_key="k",
        model="m",
        http=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def _chat_response(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": content}}],
            "usage": {"total_tokens": 12},
        },
    )


def test_client_extracts_json_from_fenced_block():
    client = _client(lambda request: _chat_response("好的：\n```json\n{\"ok\": true}\n```"))
    assert client.complete_json(system="s", user="u") == {"ok": True}
    assert client.last_usage["total_tokens"] == 12


def test_client_rejects_non_json():
    client = _client(lambda request: _chat_response("我觉得这题应该选 C"))
    with pytest.raises(LLMFormatError):
        client.complete_json(system="s", user="u")


def test_client_flags_truncated_output():
    """finish_reason=length 时要把真因说清楚，而不是含糊的「不是 JSON」。

    否则下次再撞 max_tokens 截断，看日志的人会去查提示词/模型/JSON 模式，
    而真因是配额不够。这里断言错误信息里带「截断」字样。
    """
    truncated = httpx.Response(
        200,
        json={
            "choices": [
                {
                    "finish_reason": "length",
                    "message": {"content": '{"is_correct": false, "error_type": "logic_'},
                }
            ],
            "usage": {"total_tokens": 900},
        },
    )
    client = _client(lambda request: truncated)
    # 连截两次 = 降级重试也救不回来，才抛给用户；文案里仍要说清是截断
    with pytest.raises(LLMTruncatedError) as exc_info:
        client.complete_json(system="s", user="u")
    assert "截断" in str(exc_info.value)
    assert exc_info.value.code == LLMFormatError.code, "对外仍是 LLM_ERROR 语义，契约不用改"


# ---------- 连接复用与截断降级重试（#99）----------


def _truncated_response() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [
                {
                    "finish_reason": "length",
                    "message": {"content": '{"is_correct": false, "err'},
                }
            ],
            "usage": {"total_tokens": 900},
        },
    )


def test_client_builds_one_pool_and_reuses_it(monkeypatch):
    """两次 complete_json 只能建一个 httpx.Client（一次诊断两次调用，#99）。

    没有这一条的话，很容易被人“顺手”改回 `with httpx.Client(...)`：
    功能完全正常、测试也全绿，只是每次诊断白付一次 DNS + TCP + TLS。
    """
    import ai.client as client_module

    built: list[httpx.Client] = []
    real_client = httpx.Client

    def factory(*args, **kwargs):
        kwargs.pop("transport", None)
        made = real_client(*args, transport=httpx.MockTransport(lambda request: _chat_response('{"ok": true}')), **kwargs)
        built.append(made)
        return made

    monkeypatch.setattr(client_module.httpx, "Client", factory)
    client = LLMClient(base_url="http://stub/v1", api_key="k", model="m")
    try:
        client.complete_json(system="s", user="u")
        client.complete_json(system="s", user="u")
    finally:
        client.close()

    assert len(built) == 1, f"应只建一个连接池，实际建了 {len(built)} 个"
    assert built[0].is_closed, "close() 要关掉自建连接池，别让 socket 悬着"


def test_client_does_not_close_injected_pool():
    """注入的 http 由调用方负责关（测试里到处传 MockTransport，别替人关）。"""
    injected = httpx.Client(transport=httpx.MockTransport(lambda request: _chat_response('{"ok": true}')))
    client = LLMClient(base_url="http://stub/v1", api_key="k", model="m", http=injected)
    try:
        client.complete_json(system="s", user="u")
        client.close()
        assert not injected.is_closed
    finally:
        injected.close()


def test_truncation_retries_once_with_bigger_budget():
    """截断是可自愈的：抬 max_tokens 再试一次（#99）。

    断言的是**重试请求本身**的参数，而不是“有没有报错”——后者靠不住。
    默认端点不认 thinking 参数，所以重试体里也不能凭空多出它（#111）。
    """
    seen: list[dict] = []

    def handler(request):
        seen.append(json.loads(request.content))
        if len(seen) == 1:
            return _truncated_response()
        return _chat_response('{"ok": true}')

    client = _client(handler)
    assert client.complete_json(system="s", user="u", max_tokens=1400) == {"ok": True}

    assert len(seen) == 2, "应恰好重试一次"
    assert seen[0]["max_tokens"] == 1400
    assert seen[1]["max_tokens"] == 2100, "重试要把配额抬到 1.5 倍"
    assert "thinking" not in seen[0], "第一次不该擅自改调用参数"
    assert "thinking" not in seen[1], (
        "端点没开 thinking 时重试也不能注入：OpenAI 官方等端点对未知参数硬 400，"
        "会把可自愈的截断变成必定失败（#111）"
    )


def test_truncation_retry_disables_thinking_when_endpoint_accepts_it():
    """开了 thinking 的端点（reasoning 模型）重试时要把思考链关掉，把配额全留给 JSON。"""
    seen: list[dict] = []

    def handler(request):
        seen.append(json.loads(request.content))
        if len(seen) == 1:
            return _truncated_response()
        return _chat_response('{"ok": true}')

    client = LLMClient(
        base_url="http://stub/v1",
        api_key="k",
        model="m",
        thinking_disabled=True,
        http=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    assert client.complete_json(system="s", user="u", max_tokens=1400) == {"ok": True}

    assert len(seen) == 2
    assert seen[0]["thinking"] == {"type": "disabled"}
    assert seen[1]["thinking"] == {"type": "disabled"}, "重试仍要关思考链"
    assert seen[1]["max_tokens"] == 2100


def test_truncation_retry_happens_only_once():
    """抬了配额还截断 → 直接抛，不能无限重试把一次诊断拖成几十秒。"""
    seen = {"n": 0}

    def handler(request):
        seen["n"] += 1
        return _truncated_response()

    client = _client(handler)
    with pytest.raises(LLMTruncatedError):
        client.complete_json(system="s", user="u")
    assert seen["n"] == 2


def test_truncation_retry_does_not_swallow_429():
    """429 不能被截断重试分支吞掉：限流要立刻按 429 抛给前端（前端按 retryable 退避）。"""
    seen = {"n": 0}

    def handler(request):
        seen["n"] += 1
        return httpx.Response(429, text="slow down")

    client = _client(handler)
    with pytest.raises(LLMRateLimitError):
        client.complete_json(system="s", user="u")
    assert seen["n"] == 1


def test_truncation_retry_does_not_swallow_timeout():
    """超时同理：一次已等满设定值，不能被当成截断去再等一次。"""
    seen = {"n": 0}

    def handler(request):
        seen["n"] += 1
        raise httpx.ReadTimeout("too slow", request=request)

    client = _client(handler)
    with pytest.raises(LLMTimeoutError):
        client.complete_json(system="s", user="u")
    assert seen["n"] == 1


def test_client_injects_thinking_only_when_enabled():
    """thinking 参数默认不注入（保持端点兼容），显式开启才带。"""
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return _chat_response('{"ok": true}')

    # 默认：不带 thinking
    _client(handler).complete_json(system="s", user="u")
    assert "thinking" not in seen["body"]

    # 显式开启：带 thinking={"type": "disabled"}
    client = LLMClient(
        base_url="http://stub/v1",
        api_key="k",
        model="m",
        thinking_disabled=True,
        http=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    client.complete_json(system="s", user="u")
    assert seen["body"].get("thinking") == {"type": "disabled"}


def test_client_maps_429_to_rate_limit():
    client = _client(lambda request: httpx.Response(429, text="slow down"))
    with pytest.raises(LLMRateLimitError):
        client.complete_json(system="s", user="u")


def test_client_retries_once_on_5xx():
    seen = {"n": 0}

    def handler(request):
        seen["n"] += 1
        if seen["n"] == 1:
            return httpx.Response(503, text="busy")
        return _chat_response(json.dumps({"ok": True}))

    client = _client(handler)
    assert client.complete_json(system="s", user="u") == {"ok": True}
    assert seen["n"] == 2


def test_client_maps_timeout_to_llm_timeout():
    def handler(request):
        raise httpx.ReadTimeout("too slow", request=request)

    client = _client(handler)
    with pytest.raises(LLMTimeoutError):
        client.complete_json(system="s", user="u")


def test_client_gives_up_after_two_attempts():
    def handler(request):
        return httpx.Response(500, text="boom")

    client = _client(handler)
    with pytest.raises(LLMError):
        client.complete_json(system="s", user="u")


def test_client_does_not_retry_on_timeout():
    """超时不重试：一次已等满 LLM_TIMEOUT_SECONDS，立刻再等一次只是让用户多等一倍。

    这条同时把「一次诊断的最坏耗时」钉在 2 × 30s 附近。如果哪天有人把
    LLMTimeoutError.transient 改回 True，两次调用 × 两次尝试 = 120s，
    远超契约承诺，前端会在半路掐断连接，用户看到的是假超时。
    """
    seen = {"n": 0}

    def handler(request):
        seen["n"] += 1
        raise httpx.ReadTimeout("too slow", request=request)

    client = _client(handler)
    with pytest.raises(LLMTimeoutError):
        client.complete_json(system="s", user="u")
    assert seen["n"] == 1


def test_verdict_accepts_string_boolean():
    """LLM_JSON_MODE=false 时模型常把布尔写成字符串，不能靠 bool() 猜。"""
    verdict = normalize_verdict({**VERDICT_WRONG, "is_correct": "false"})
    assert verdict["is_correct"] is False
    assert verdict["error_step_no"] == 3

    verdict = normalize_verdict({**VERDICT_CORRECT, "is_correct": "true"})
    assert verdict["is_correct"] is True


def test_verdict_rejects_unparsable_boolean():
    """认不出来就报错，绝不默认成「判对」——那会把错题静默当成对的。"""
    with pytest.raises(LLMFormatError):
        normalize_verdict({**VERDICT_WRONG, "is_correct": "大概不对"})

    with pytest.raises(LLMFormatError):
        normalize_verdict({**VERDICT_WRONG, "is_correct": None})


def test_upper_code_expands_to_children_for_similar_questions():
    """模型输出上位 code 时，检索要展开到 children，否则同考点题一道都召不回。"""
    coarse = {
        **VERDICT_WRONG,
        "knowledge_points": [
            {"code": "CALC-DERIV", "name": "导数计算", "confidence": 0.9}
        ],
    }
    bank = QuestionBank(
        [
            {
                "text": "已知 f(x)=ln(x^2+1)，求 f'(1)。",
                "knowledge_point": "CALC-DERIV-CHAIN",
                "difficulty": "medium",
            }
        ]
    )

    result = run(
        question="求 y=sin(2x) 的导数。",
        answer="y'=2cos(2x)。",
        client=FakeClient(coarse, STEPS_WRONG),
        bank=bank,
    )

    assert [q["knowledge_point"] for q in result.similar_questions] == [
        "CALC-DERIV-CHAIN"
    ]