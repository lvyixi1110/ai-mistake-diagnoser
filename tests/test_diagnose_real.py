"""真实链路（PIPELINE_READY=True）的接口行为。

模型调用被替换成 FakeClient，所以这些用例不需要密钥、不产生费用，
但覆盖的是「配了密钥之后」的那条路径。
"""

import uuid
from types import SimpleNamespace

import pytest

from ai.errors import LLMConfigError, LLMRateLimitError, LLMTimeoutError
from app.services import diagnosis as diagnosis_service
from fakes import STEPS_WRONG, VERDICT_WRONG, FakeClient

QUESTION = "求 f(x)=x^3-3x^2+2 在区间 [-1,4] 上的最大值与最小值。"
ANSWER = "f'(x)=3x^2-6x，令其为 0 得 x=0 或 x=2；f(0)=2，f(2)=-2，所以最大值是 2。"


def _payload() -> dict:
    return {
        "request_id": str(uuid.uuid4()),
        "question": {"text": QUESTION, "subject": "math"},
        "student_answer": {"text": ANSWER},
        "options": {"need_similar_questions": True, "similar_count": 2},
    }


@pytest.fixture
def real_mode(monkeypatch):
    """把服务切到「已配置密钥」状态，但不真的发请求。"""

    def fake_settings():
        return SimpleNamespace(
            use_fake_data=False,
            llm_api_key="k",
            llm_base_url="http://stub/v1",
            llm_model="fake-model",
            llm_timeout_seconds=30,
            llm_json_mode=True,
            prompt_version="v0.2.0",
        )

    monkeypatch.setattr(diagnosis_service, "get_settings", fake_settings)
    return monkeypatch


def test_real_pipeline_returns_non_fake_result(client, real_mode):
    real_mode.setattr(
        diagnosis_service, "_build_llm_client", lambda: FakeClient(VERDICT_WRONG, STEPS_WRONG)
    )

    res = client.post("/api/diagnose", json=_payload())
    assert res.status_code == 200
    body = res.json()

    assert body["meta"]["fake_mode"] is False
    assert body["meta"]["model"] == "fake-model"
    assert body["verdict"]["error_step_no"] == 3
    assert body["verdict"]["error_type"] == "logic_gap"
    assert len(body["steps"]) == 2
    assert body["steps"][-1]["status"] == "error"
    assert body["knowledge_points"][0]["code"] == "CALC-DERIV-EXTREMUM"
    assert len(body["similar_questions"]) <= 2
    assert all(item["answer_available"] is False for item in body["similar_questions"])


def test_timeout_maps_to_504(client, real_mode):
    def boom():
        raise LLMTimeoutError("模型调用超时，请稍后重试。")

    real_mode.setattr(diagnosis_service, "_build_llm_client", boom)

    res = client.post("/api/diagnose", json=_payload())
    assert res.status_code == 504
    error = res.json()["error"]
    assert error["code"] == "LLM_TIMEOUT"
    assert error["retryable"] is True


def test_rate_limit_maps_to_429(client, real_mode):
    def boom():
        raise LLMRateLimitError("模型服务限流，请稍后重试。")

    real_mode.setattr(diagnosis_service, "_build_llm_client", boom)

    res = client.post("/api/diagnose", json=_payload())
    assert res.status_code == 429
    assert res.json()["error"]["code"] == "RATE_LIMITED"


def test_missing_config_is_not_retryable(client, real_mode):
    def boom():
        raise LLMConfigError("已配置 LLM_API_KEY，但缺少 LLM_BASE_URL。")

    real_mode.setattr(diagnosis_service, "_build_llm_client", boom)

    res = client.post("/api/diagnose", json=_payload())
    assert res.status_code == 500
    error = res.json()["error"]
    assert error["code"] == "INTERNAL_ERROR"
    assert error["retryable"] is False
    assert "LLM_BASE_URL" in error["message"]


def test_pipeline_ready_flag_is_on():
    assert diagnosis_service.PIPELINE_READY is True