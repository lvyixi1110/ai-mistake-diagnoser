"""契约冒烟测试：字段口径以 docs/api-contract.md 为准。

这些用例的作用是「锁住」契约——改动响应结构时会先在这里失败，
提醒作者同步修改文档与前端。

注意：断言只描述**契约允许的形状与内部一致性**，不断言具体诊断内容。
早期版本断言了「第 3 步必错」这类演示数据里的具体值，结果真链路一接就红，
而红的原因不是回归、是测试自己写错了。
"""

import uuid

import pytest

from ai.errors import LLMConfigError
from app import __version__
from app.core.config import get_settings
from app.core.errors import PipelineNotReadyError
from app.schemas.diagnosis import DiagnoseRequest
from app.services import diagnosis as diagnosis_service

VALID_ERROR_TYPES = {
    "concept_confusion",
    "formula_misuse",
    "logic_gap",
    "calculation_slip",
    "misreading",
}

DEMO_QUESTION = "求函数 f(x)=x^3-3x^2+2 在区间 [-1,4] 上的最大值与最小值。"
DEMO_WRONG_ANSWER = (
    "f'(x)=3x^2-6x，令 f'(x)=0 得 x=0 或 x=2。"
    "f(0)=2，f(2)=-2，所以最大值是 2，最小值是 -2。"
)

requires_fake_mode = pytest.mark.skipif(
    not get_settings().use_fake_data,
    reason="演示数据只在假数据模式下返回",
)
requires_real_pipeline = pytest.mark.skipif(
    get_settings().use_fake_data,
    reason="全对分支需要真实链路判定，假数据模式固定返回错解结论",
)


def payload(**overrides):
    body = {
        "request_id": str(uuid.uuid4()),
        "question": {"text": DEMO_QUESTION, "subject": "math"},
        "student_answer": {"text": DEMO_WRONG_ANSWER},
        "options": {"need_similar_questions": True, "similar_count": 3},
    }
    body.update(overrides)
    return body


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["version"] == __version__
    assert isinstance(body["pipeline_ready"], bool)
    assert isinstance(body["fake_mode"], bool)


def test_openapi_version_matches_release_version(client):
    """/docs 与 /openapi.json 显示的版本必须与交付版本同源。

    之前 FastAPI(version="0.1.0") 硬编码，仓库发到 v0.2.1 时打开 /docs 还是 0.1.0，
    演示时当场对不上账（#97）。这条把「只有一处版本号来源」锁住。
    """
    info = client.get("/openapi.json").json()["info"]
    assert info["version"] == __version__
    assert client.get("/api/health").json()["version"] == info["version"]


def test_health_fake_mode_matches_diagnose(client):
    """health 与 diagnose 对「此刻是不是演示数据」必须给同一个答案。

    PIPELINE_READY 被固定成 True 之后，health 原来写的是
    `use_fake_data and not PIPELINE_READY`——恒为 False。于是没配密钥的机器，
    /api/health 说「不是假数据」，而 /api/diagnose 返回的正是演示数据。
    两处不一致时人会先信 health，所以这条用用例把「说法一致」锁住。
    """
    health = client.get("/api/health").json()
    result = client.post("/api/diagnose", json=payload())
    assert result.status_code == 200
    assert health["fake_mode"] is result.json()["meta"]["fake_mode"]


def test_diagnose_response_matches_contract(client):
    res = client.post("/api/diagnose", json=payload())
    assert res.status_code == 200

    body = res.json()
    for key in (
        "request_id",
        "diagnosis_id",
        "verdict",
        "steps",
        "knowledge_points",
        "similar_questions",
        "meta",
    ):
        assert key in body, f"响应缺少契约字段 {key}"

    verdict = body["verdict"]
    assert isinstance(verdict["is_correct"], bool)
    assert isinstance(verdict["secondary_types"], list)
    assert verdict["summary"]

    # 约定：全对时 error_step_no / error_type 为 null；判错时两者必须同时有值
    if verdict["error_step_no"] is None:
        assert verdict["error_type"] is None, "error_step_no 为 null 时 error_type 也必须为 null"
    else:
        assert isinstance(verdict["error_step_no"], int) and verdict["error_step_no"] >= 1
        assert verdict["error_type"] in VALID_ERROR_TYPES

    # 全对时 steps 允许为空：契约只要求「至少包含首个出错步骤」，没有错就没有必填的步骤。
    # 这里不能无条件断言非空，否则真链路判出一道全对的题就会红，而原因是测试写错了。
    # （这条断言曾在 #28 改成条件式，合并 (#24) 时被覆盖，本 PR 一并恢复。）
    if verdict["error_step_no"] is not None:
        assert body["steps"], "判错时 steps 不能为空：契约要求至少包含首个出错步骤"
    for step in body["steps"]:
        assert step["status"] in {"ok", "error", "uncertain"}

    assert len(body["knowledge_points"]) <= 3, "知识点最多 3 个（Top-3 指标口径）"
    assert all(kp["code"] for kp in body["knowledge_points"])
    assert all(q["answer_available"] is False for q in body["similar_questions"])

    # meta 只用于调试，但 fake_mode 必须如实反映来源——它决定前端是否挂黄条
    assert isinstance(body["meta"]["fake_mode"], bool)


def test_error_step_is_marked_in_steps(client):
    """首个出错步骤必须出现在 steps 里，并且被标记为 error。"""
    body = client.post("/api/diagnose", json=payload()).json()
    error_step_no = body["verdict"]["error_step_no"]
    if error_step_no is None:
        pytest.skip("本条判为全对，无出错步骤可校验")

    matched = [s for s in body["steps"] if s["step_no"] == error_step_no]
    assert matched, f"steps 里没有 error_step_no={error_step_no} 对应的步骤"
    assert matched[0]["status"] == "error", "首个出错步骤在 steps 里的 status 必须是 error"


def test_knowledge_points_sorted_by_confidence(client):
    points = client.post("/api/diagnose", json=payload()).json()["knowledge_points"]
    confidences = [kp["confidence"] for kp in points]
    assert confidences == sorted(confidences, reverse=True), "知识点须按 confidence 降序"


@requires_fake_mode
def test_demo_result_is_labeled_fake(client):
    """演示数据必须自带 fake_mode=true，且结论里写明「与所提题目无关」。

    前一半是防「配了密钥就把演示数据当真结果」的护栏：一旦这条红了，
    说明有人把 fake_mode 绑回了「有没有 LLM_API_KEY」。

    后一半是演示当天的保险（#102）：假数据模式返回的是固定示例，问什么题都说
    「漏掉端点 x=4」。只挂一条黄条不够——观众会读成「系统没读题」，所以
    `verdict.summary` 必须以「【演示模式·固定示例…】」开头（契约 §3 的文案约束）。
    """
    body = client.post("/api/diagnose", json=payload()).json()
    assert body["meta"]["fake_mode"] is True, "演示数据必须以 fake_mode=true 返回"
    summary = body["verdict"]["summary"]
    assert summary.startswith("【演示模式·固定示例"), summary[:40]
    assert "与您提交的题目无关" in summary


@requires_real_pipeline
def test_correct_solution_reports_no_error(client):
    """全对分支：is_correct=true，且没有出错步骤。"""
    res = client.post(
        "/api/diagnose",
        json=payload(
            student_answer={
                "text": "f'(x)=3x^2-6x，令 f'(x)=0 得 x=0 或 x=2。"
                "比较驻点与端点：f(0)=2，f(2)=-2，f(-1)=-2，f(4)=18，"
                "故最大值 18，最小值 -2。"
            }
        ),
    )
    assert res.status_code == 200
    verdict = res.json()["verdict"]
    assert verdict["is_correct"] is True
    assert verdict["error_step_no"] is None
    assert verdict["error_type"] is None


def test_configured_key_never_falls_back_to_demo(monkeypatch):
    """配了密钥就走真实链路：配置不全时抛错，绝不能落回演示数据。

    M2 接通后 `PIPELINE_READY=True`，501 分支不会再被走到；
    这里锁住的是更根本的一条约束——只要有密钥，就绝不许返回演示结果。
    """

    class _Configured:
        use_fake_data = False
        llm_api_key = "k"
        llm_base_url = ""
        llm_model = ""
        llm_timeout_seconds = 30
        llm_json_mode = True

    monkeypatch.setattr(diagnosis_service, "get_settings", lambda: _Configured())
    with pytest.raises(LLMConfigError):
        diagnosis_service._run_pipeline(DiagnoseRequest(**payload()))


def test_no_key_still_demo_when_pipeline_ready(monkeypatch):
    """没配密钥时，即使链路已接通也必须走演示数据。

    锁的是判定顺序：先看密钥、后就绪。写反了（先判 PIPELINE_READY）会让
    `PIPELINE_READY=True` 之后的每台无密钥机器都拿空密钥去调模型，
    报出来的是鉴权错而不是「你还没配密钥」。
    """

    class _NoKey:
        use_fake_data = True
        llm_model = "stub"
        prompt_version = "v0.2.0"

    monkeypatch.setattr(diagnosis_service, "get_settings", lambda: _NoKey())
    monkeypatch.setattr(diagnosis_service, "PIPELINE_READY", True)
    res = diagnosis_service._run_pipeline(DiagnoseRequest(**payload()))
    assert res.meta.fake_mode is True


def test_pipeline_not_ready_maps_to_501(client, monkeypatch):
    def boom(_req):
        raise PipelineNotReadyError("链路未接入")

    monkeypatch.setattr(diagnosis_service, "diagnose", boom)
    res = client.post("/api/diagnose", json=payload())
    assert res.status_code == 501
    body = res.json()
    assert body["error"]["code"] == "PIPELINE_NOT_READY"
    assert body["error"]["retryable"] is False


def test_similar_count_is_respected(client):
    res = client.post(
        "/api/diagnose",
        json=payload(options={"need_similar_questions": True, "similar_count": 2}),
    )
    assert res.status_code == 200
    assert len(res.json()["similar_questions"]) == 2


def test_similar_questions_can_be_skipped(client):
    res = client.post(
        "/api/diagnose",
        json=payload(options={"need_similar_questions": False, "similar_count": 3}),
    )
    assert res.status_code == 200
    assert res.json()["similar_questions"] == []


def test_missing_student_answer_is_invalid_request(client):
    body = payload()
    body.pop("student_answer")
    res = client.post("/api/diagnose", json=body)
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "INVALID_REQUEST"
    assert res.json()["error"]["retryable"] is False


def test_overlong_question_returns_text_too_long(client):
    res = client.post(
        "/api/diagnose",
        json=payload(question={"text": "题" * 2001, "subject": "math"}),
    )
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "TEXT_TOO_LONG"


def test_empty_question_is_invalid_request_not_422(client):
    """空题面走字段校验的 400，**不引入 422**。

    契约 §3 曾列过 `422 QUESTION_UNPARSEABLE`（「题面无法识别」），但全仓
    没有实现它：判「有没有实质内容」只能靠关键词，「求导」「证一下」这类
    合法短题面会被误伤。已按 #11 后端 review 的结论从契约删掉，这里锁住
    「删掉之后仍然只有 400 一条路」，免得以后又有人补一个 422 回来。
    """
    res = client.post(
        "/api/diagnose",
        json=payload(question={"text": "", "subject": "math"}),
    )
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "INVALID_REQUEST"
    assert res.json()["error"]["retryable"] is False


def test_rag_unavailable_maps_to_503(client, monkeypatch):
    """题库不可用 → 503 `RAG_UNAVAILABLE`，整单失败，且**不把内部路径吐给用户**。

    `ai/rag/retriever.py::QuestionBank.load` 在题库文件缺失 / 非法 JSON /
    结构不符时抛 `RAGUnavailableError`，这里锁四件事：

    1. `status_by_code` 漏掉这条会静默降级成 500，前端分不清「检索挂了」和「服务崩了」；
    2. 异常自带说明里有题库**绝对路径**，message 必须换成固定用户文案
       （`AIError.user_message`），否则前端 `{{ error.message }}` 会把它渲染出来；
    3. 题库缺失是部署问题，`retryable=false`，不给重试按钮；
    4. 错误响应要带回**请求体里的那个** `request_id`——`_peek_request_id` 的兜底值
       是字符串 `"unknown"`，只断言 `body["request_id"]` 非空会把它放过去。
    """
    from ai.errors import RAGUnavailableError

    def boom(_req):
        raise RAGUnavailableError(r"题库文件不存在：C:\work\ai\rag\questions.json")

    monkeypatch.setattr(diagnosis_service, "diagnose", boom)
    body_in = payload()
    res = client.post("/api/diagnose", json=body_in)

    assert res.status_code == 503
    body = res.json()
    assert body["error"]["code"] == "RAG_UNAVAILABLE"
    assert body["error"]["retryable"] is False
    assert body["request_id"] == body_in["request_id"]

    message = body["error"]["message"]
    assert message == RAGUnavailableError.user_message
    for leak in ("questions.json", "C:\\", "C:/", "ai\\rag", "ai/rag"):
        assert leak not in message, f"503 的 message 不应包含内部路径片段：{leak}"


def test_every_ai_error_has_fixed_user_message(client, monkeypatch):
    """全称约束：每个 `AIError` 子类都必须自带固定文案，`LLMConfigError` 是唯一例外。

    这条是「防下一个异常类」的：契约 §3 的 message 约束对**所有**错误码成立，
    但漏一个子类不会有任何报错——新异常只要 `user_message` 留空，`str(exc)`
    就会直出，等有人真在页面上看到内部路径才会发现。逐类扫一遍最省事。
    """
    import ai.errors as errors

    exempt = {"LLMConfigError"}  # 有意保留排障线索，见 #69
    classes = [
        obj
        for obj in vars(errors).values()
        if isinstance(obj, type) and issubclass(obj, errors.AIError) and obj is not errors.AIError
    ]
    assert classes, "没扫到任何 AIError 子类，说明这条断言失效了，别当成通过"

    for cls in classes:
        if cls.__name__ in exempt:
            assert cls.user_message is None, f"{cls.__name__} 应保留自述（排障线索）"
            continue
        message = cls.user_message
        assert message, f"{cls.__name__} 缺 user_message：message 会直出 str(exc)"
        for leak in ("C:\\", "C:/", "http://", "https://", "sk-", "/app/", "File "):
            assert leak not in message, f"{cls.__name__}.user_message 含内部细节：{leak}"
        assert message.endswith(("。", "！", "？")), f"{cls.__name__} 的文案应当是完整句子"


def test_llm_error_message_hides_upstream_body(client, monkeypatch):
    """`LLM_ERROR` → 500，message 必须是固定文案，不能带上游原始报文。

    `ai/client.py:122` 把上游 4xx 的 `response.text[:160]` 拼进异常自述，里面可能是
    网关报错、请求 id，极端情况下回显密钥片段。这段一旦直出，前端 `{{ error.message }}`
    就把它渲染到页面上——契约 §3 的 message 约束对**所有**码都成立，不只是 503（#69）。
    """
    from ai.errors import LLMError

    upstream = (
        r'模型调用失败（HTTP 400）：{"error":"invalid api key",'
        r'"key":"sk-6f0a1b2c3d4e5f60","path":"C:\work\backend\.env"}'
    )
    exc = LLMError(upstream)

    def boom(_req):
        raise exc

    monkeypatch.setattr(diagnosis_service, "diagnose", boom)
    res = client.post("/api/diagnose", json=payload())

    assert res.status_code == 500
    body = res.json()
    assert body["error"]["code"] == "LLM_ERROR"
    # 模型服务抖动值得重试，前端应显示重试按钮
    assert body["error"]["retryable"] is True

    message = body["error"]["message"]
    assert message == LLMError.user_message
    for leak in ("sk-6f0a", "invalid api key", "C:\\", "C:/", ".env"):
        assert leak not in message, f"500 的 message 不应包含上游报文片段：{leak}"
    # 详情不能因此丢掉：服务日志（ai_exception_handler 的 warning）还要能查到原文
    assert "sk-6f0a" in str(exc)


def test_llm_format_error_message_hides_model_output(client, monkeypatch):
    """`LLMFormatError` → 500，message 不能回显模型原始输出。

    这条比「上游报文」更硬：模型原始输出里通常带着**题目原文与学生答案**
    （`ai/client.py:165` 的 `text[:120]`、`ai/schema.py:65` 的 `value!r`）。
    那不属于内部凭证，但属于用户内容，不该出现在一个会被原样渲染的字段里。
    """
    from ai.errors import LLMFormatError

    exc = LLMFormatError(f"模型返回不是 JSON：{DEMO_QUESTION}")

    def boom(_req):
        raise exc

    monkeypatch.setattr(diagnosis_service, "diagnose", boom)
    res = client.post("/api/diagnose", json=payload())

    assert res.status_code == 500
    body = res.json()
    assert body["error"]["code"] == "LLM_ERROR"
    message = body["error"]["message"]
    assert message == LLMFormatError.user_message
    assert DEMO_QUESTION[:10] not in message, "message 不应回显题面"
    assert DEMO_QUESTION[:10] in str(exc)


def test_llm_config_error_keeps_actionable_hint(client, monkeypatch):
    """`INTERNAL_ERROR`（配置缺失）有意**保留**可操作提示，不给固定文案。

    它是部署者唯一能知道「到底缺哪个环境变量」的线索；自述里的 URL 是公共示例端点，
    配置项名也不敏感，清洗范围不该覆盖它（#69 的口径）。
    """
    from ai.errors import LLMConfigError

    hint = "未配置模型：请在 .env 里填 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL。"

    def boom(_req):
        raise LLMConfigError(hint)

    monkeypatch.setattr(diagnosis_service, "diagnose", boom)
    res = client.post("/api/diagnose", json=payload())

    assert res.status_code == 500
    body = res.json()
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert body["error"]["retryable"] is False
    assert body["error"]["message"] == hint, "配置类错误的排障线索必须原样保留"


def test_same_request_id_is_idempotent(client):
    body = payload()
    first = client.post("/api/diagnose", json=body).json()
    second = client.post("/api/diagnose", json=body).json()
    assert first["diagnosis_id"] == second["diagnosis_id"], "同一 request_id 应返回同一结果"


def test_history_roundtrip(client):
    created = client.post("/api/diagnose", json=payload()).json()
    diagnosis_id = created["diagnosis_id"]

    listed = client.get("/api/history?page=1&page_size=10")
    assert listed.status_code == 200
    body = listed.json()
    assert {"items", "total", "page", "page_size"} <= set(body.keys())
    assert body["page"] == 1 and body["page_size"] == 10
    hit = next(item for item in body["items"] if item["diagnosis_id"] == diagnosis_id)
    # 契约 §4.2：列表项字段形状
    assert {"diagnosis_id", "question_preview", "error_type", "is_correct", "summary", "created_at"} <= set(hit.keys())
    assert isinstance(hit["is_correct"], bool)
    assert len(hit["question_preview"]) <= 80

    fetched = client.get(f"/api/history/{diagnosis_id}")
    assert fetched.status_code == 200
    assert fetched.json()["diagnosis_id"] == diagnosis_id

    assert client.delete(f"/api/history/{diagnosis_id}").status_code == 204
    assert client.get(f"/api/history/{diagnosis_id}").status_code == 404


def test_history_page_overflow_returns_empty_not_clamp(client):
    """契约 §4.2：page 越界时返回空 items、total 仍为真实总数、page 原样回传，服务端不回退。"""
    client.post("/api/diagnose", json=payload())
    res = client.get("/api/history?page=99&page_size=10")
    assert res.status_code == 200
    body = res.json()
    assert body["items"] == []
    assert body["page"] == 99
    assert body["total"] >= 1


def test_history_query_validation(client):
    """契约 §4.2：page < 1 或 page_size 越界返回 400 INVALID_REQUEST（统一校验约定）。"""
    r1 = client.get("/api/history?page=0")
    assert r1.status_code == 400
    assert r1.json()["error"]["code"] == "INVALID_REQUEST"
    r2 = client.get("/api/history?page_size=101")
    assert r2.status_code == 400
    assert r2.json()["error"]["code"] == "INVALID_REQUEST"


def test_summary_shape(client):
    res = client.get("/api/report/summary")
    assert res.status_code == 200
    body = res.json()
    assert "total" in body
    assert "error_type_distribution" in body
    assert "top_knowledge_points" in body


def test_rejects_non_sqlite_database_url():
    """非 SQLite 连接串必须报错，不能回落到 :memory:。

    回落过的真实故障：队友 .env 还留着早期那份 mssql 连接串 → 数据库变成内存库
    → /api/health 依然 200 说 ok，而 /api/diagnose 报 "no such table: diagnoses"，
    错误信息没有一个字指向 .env。宁可启动即失败。
    """
    from app.core.config import Settings

    settings = Settings(
        database_url="mssql+pyodbc://localhost/aimd?driver=ODBC+Driver+18+for+SQL+Server"
    )
    with pytest.raises(ValueError, match="只支持 SQLite"):
        settings.sqlite_path


def test_rejects_sqlite_url_without_path():
    from app.core.config import Settings

    settings = Settings(database_url="sqlite://")
    with pytest.raises(ValueError, match="三条斜杠"):
        settings.sqlite_path


def test_accepts_relative_and_in_memory_sqlite_urls():
    from app.core.config import Settings

    assert Settings(database_url="sqlite:///./data/app.db").sqlite_path == "./data/app.db"
    # :memory: 仍然允许（单测与临时校验会用），但它是显式写的，不是兜底来的
    assert Settings(database_url="sqlite:///:memory:").sqlite_path == ":memory:"


def test_unknown_api_path_any_method_returns_contract_json(client):
    """/api 命名空间下未命中业务路由的请求，无论 GET 还是 POST，都返回契约形状错误。

    背景：SPA fallback 只注册了 GET，GET /api/foo 由 fallback 兜成契约 JSON，
    但 POST /api/foo 命不中任何路由、也不进 fallback，会落到 Starlette 默认的
    {"detail":"Not Found"}——同一「接口不存在」，两种响应形状。用
    http_exception_handler 统一后，两种方法都应返回 error_body 形状
    （不再有 Starlette 默认的 {"detail": ...}）。
    """
    for method in ("get", "post"):
        r = getattr(client, method)("/api/definitely-not-a-route")
        # 状态码可能是 404（GET 走 fallback /api 分支）或 405（POST 被算作
        # 与 catch-all GET 路由 PARTIAL match），但形状必须统一成契约 JSON
        assert r.status_code in (404, 405)
        assert "application/json" in r.headers["content-type"]
        body = r.json()
        assert body["error"]["code"] in ("NOT_FOUND", "METHOD_NOT_ALLOWED")
        assert "detail" not in body


def test_wrong_method_returns_405_method_not_allowed(client):
    """/api 下「路径存在但方法不对」返回 405 METHOD_NOT_ALLOWED，且带 Allow 头。

    405 不能顶着 NOT_FOUND 的 code：前端按 code 分支时，方法不对应渲染
    「方法不允许」，而不是「记录不存在」。同时 RFC 7231 要求 405 必须带
    Allow 头列出支持的方法，异常处理器不能把 exc.headers 吃掉。
    """
    # POST /api/history：路径存在（history 只有 GET），方法不对 → 稳定 405
    r = client.post("/api/history")
    assert r.status_code == 405
    assert "application/json" in r.headers["content-type"]
    assert r.headers.get("allow") is not None
    assert "GET" in r.headers["allow"].upper()
    body = r.json()
    assert body["error"]["code"] == "METHOD_NOT_ALLOWED"
    assert "detail" not in body
