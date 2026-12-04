"""契约冒烟测试：字段口径以 docs/api-contract.md 为准。

这些用例的作用是「锁住」契约——改动响应结构时会先在这里失败，
提醒作者同步修改文档与前端。
"""

import uuid

VALID_ERROR_TYPES = {
    "concept_confusion",
    "formula_misuse",
    "logic_gap",
    "calculation_slip",
    "misreading",
}


def payload(**overrides):
    body = {
        "request_id": str(uuid.uuid4()),
        "question": {"text": "求 f(x)=x^3-3x 在 [-2,2] 上的最值。", "subject": "math"},
        "student_answer": {"text": "求导后代入驻点，得最大值 2、最小值 -2。"},
        "options": {"need_similar_questions": True, "similar_count": 3},
    }
    body.update(overrides)
    return body


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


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
    assert verdict["error_type"] in VALID_ERROR_TYPES
    assert isinstance(verdict["error_step_no"], int)
    assert isinstance(verdict["secondary_types"], list)

    for step in body["steps"]:
        assert step["status"] in {"ok", "error", "uncertain"}

    assert len(body["knowledge_points"]) <= 3, "知识点最多 3 个（Top-3 指标口径）"
    assert all(kp["code"] for kp in body["knowledge_points"])
    assert all(q["answer_available"] is False for q in body["similar_questions"])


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
    assert any(item["diagnosis_id"] == diagnosis_id for item in listed.json()["items"])

    fetched = client.get(f"/api/history/{diagnosis_id}")
    assert fetched.status_code == 200
    assert fetched.json()["diagnosis_id"] == diagnosis_id

    assert client.delete(f"/api/history/{diagnosis_id}").status_code == 204
    assert client.get(f"/api/history/{diagnosis_id}").status_code == 404


def test_summary_shape(client):
    res = client.get("/api/report/summary")
    assert res.status_code == 200
    body = res.json()
    assert "total" in body
    assert "error_type_distribution" in body
    assert "top_knowledge_points" in body
