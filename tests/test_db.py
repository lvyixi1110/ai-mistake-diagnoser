"""数据层直测（`backend/app/models/db.py`）。

在这之前 db 层**没有任何直测**，只靠 `test_contract` 经 HTTP 间接覆盖。
间接覆盖恰好屏蔽了几类真会出问题的情形：

- 幂等 TTL **过期**后的行为（contract 只测了「命中」，没测「过期应重新跑」）
- 软删之后 `get` / `list` / `summary` 是否都不再包含它
- 分页越界应返回空 items 而不是最后一页（前端 K2 就是这附近的体验）
- `summary()` 的知识点聚合顺序

这里只测**现有行为**，不改存盘格式。时间戳的本地时区比较、schema 迁移、
并发幂等是 #98 里更重的三件，需要改存盘格式，不在这批。
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.core.config import get_settings
from app.models import db


def _iso(offset_seconds: int = 0) -> str:
    """生成带本地时区的 ISO 时间串，与 `meta.created_at` 的写法一致。"""
    moment = datetime.now().astimezone() + timedelta(seconds=offset_seconds)
    return moment.isoformat(timespec="seconds")


def _payload(
    diagnosis_id: str,
    *,
    request_id: str = "req-00000001",
    is_correct: bool = False,
    error_type: str | None = "logic_gap",
    knowledge_points: list[tuple[str, str]] | None = None,
    created_at: str | None = None,
) -> dict:
    """造一条与契约 §3 同形的响应体（`save_diagnosis` 只读其中几个字段）。"""
    points = knowledge_points if knowledge_points is not None else [("CALC-LIMIT-EQUIV", "等价无穷小")]
    return {
        "diagnosis_id": diagnosis_id,
        "request_id": request_id,
        "verdict": {
            "is_correct": is_correct,
            "error_step_no": None if is_correct else 1,
            "error_type": None if is_correct else error_type,
            "secondary_types": [],
            "summary": "示例摘要",
        },
        "steps": [],
        "knowledge_points": [
            {"code": code, "name": name, "confidence": 0.9, "role": "primary"}
            for code, name in points
        ],
        "similar_questions": [],
        "meta": {
            "model": "stub",
            "latency_ms": 0,
            "rag_hit_count": 0,
            "prompt_version": "v0.2.2",
            "created_at": created_at or _iso(),
            "fake_mode": True,
        },
    }


@pytest.fixture()
def fresh_db(tmp_path, monkeypatch):
    """每个用例一个全新的 sqlite 文件，且不污染 conftest 的会话级测试库。"""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'db-test.db').as_posix()}")
    get_settings.cache_clear()
    db.init_db()
    yield
    get_settings.cache_clear()  # 还原，别让后续用例继续用这个临时库


def _save(diagnosis_id: str, **kwargs) -> None:
    payload = _payload(diagnosis_id, **kwargs)
    db.save_diagnosis(payload, "原题", "错解")


# ---------- 幂等 ----------


def test_find_by_request_id_returns_recent_result(fresh_db):
    _save("dg_1", request_id="req-aaaaaaaa")
    found = db.find_by_request_id("req-aaaaaaaa", ttl_seconds=600)
    assert found is not None
    assert found["diagnosis_id"] == "dg_1"


def test_find_by_request_id_ignores_result_older_than_ttl(fresh_db):
    """TTL 过期必须查不到——否则「10 分钟后再提交同一题」会拿到旧结果。

    这条是 contract 测试缺的那一半：那边只证明了「命中」，没证明「会过期」。
    """
    _save("dg_old", request_id="req-bbbbbbbb", created_at=_iso(-3600))
    assert db.find_by_request_id("req-bbbbbbbb", ttl_seconds=600) is None


def test_find_by_request_id_unknown_returns_none(fresh_db):
    assert db.find_by_request_id("req-never-saved", ttl_seconds=600) is None


def test_find_by_request_id_returns_latest_when_duplicated(fresh_db):
    """同一 request_id 有多条时取最新一条（ORDER BY id DESC LIMIT 1）。"""
    _save("dg_first", request_id="req-cccccccc", created_at=_iso(-10))
    _save("dg_second", request_id="req-cccccccc", created_at=_iso())
    found = db.find_by_request_id("req-cccccccc", ttl_seconds=600)
    assert found["diagnosis_id"] == "dg_second"


def test_find_by_request_id_skips_soft_deleted(fresh_db):
    _save("dg_deleted", request_id="req-dddddddd")
    assert db.soft_delete("dg_deleted") is True
    assert db.find_by_request_id("req-dddddddd", ttl_seconds=600) is None


# ---------- 软删除 ----------


def test_soft_delete_hides_from_get_list_and_summary(fresh_db):
    _save("dg_keep", request_id="req-11111111")
    _save("dg_drop", request_id="req-22222222")

    assert db.soft_delete("dg_drop") is True

    assert db.get_diagnosis("dg_drop") is None
    items, total = db.list_diagnoses(1, 20)
    assert total == 1
    assert [item["diagnosis_id"] for item in items] == ["dg_keep"]
    assert db.summary()["total"] == 1


def test_soft_delete_is_idempotent_and_reports_miss(fresh_db):
    _save("dg_once", request_id="req-33333333")
    assert db.soft_delete("dg_once") is True
    # 已经删过的再删一次：rowcount 为 0，调用方靠这个返回 404
    assert db.soft_delete("dg_once") is False
    assert db.soft_delete("dg_never_existed") is False


def test_get_diagnosis_returns_payload_roundtrip(fresh_db):
    _save("dg_round", request_id="req-44444444", knowledge_points=[("ALG-DETERMINANT", "行列式")])
    payload = db.get_diagnosis("dg_round")
    assert payload["diagnosis_id"] == "dg_round"
    assert payload["knowledge_points"][0]["code"] == "ALG-DETERMINANT"


# ---------- 分页 ----------


def test_list_diagnoses_paginates_and_counts_total(fresh_db):
    """五条 / 每页 2 条 = **真三页**，验「满页 · 满页 · 只剩一条」三种边界，且新→旧。"""
    for index in range(5):
        _save(f"dg_p{index}", request_id=f"req-page{index:04d}")

    pages = []
    for page in (1, 2, 3):
        items, total = db.list_diagnoses(page, 2)
        assert total == 5, f"第 {page} 页的 total 应是全集条数，不随页变"
        pages.append([item["diagnosis_id"] for item in items])

    assert [len(page) for page in pages] == [2, 2, 1]
    # 新→旧：第一页是最后写入的两条
    assert pages[0] == ["dg_p4", "dg_p3"]
    assert pages[1] == ["dg_p2", "dg_p1"]
    assert pages[2] == ["dg_p0"]
    # 三页拼起来不重不漏（分页最怕的重复/丢条）
    assert sorted(sum(pages, [])) == [f"dg_p{index}" for index in range(5)]


def test_list_diagnoses_page_overflow_returns_empty_not_last_page(fresh_db):
    """越界页返回空列表 + 真实 total，**不回退成最后一页**。

    前端 K2（#95）就是这附近的体验：页面得自己把页码退回去，后端口径保持「空 + total」。
    """
    _save("dg_only", request_id="req-onlyone1")
    items, total = db.list_diagnoses(99, 20)
    assert items == []
    assert total == 1


def test_list_diagnoses_truncates_long_question_preview(fresh_db):
    payload = _payload("dg_long", request_id="req-longtext")
    db.save_diagnosis(payload, "题" * 200, "答")
    items, _ = db.list_diagnoses(1, 20)
    assert len(items[0]["question_preview"]) == 80


# ---------- 聚合 ----------


def test_summary_counts_error_types_and_ranks_knowledge_points(fresh_db):
    _save("dg_s1", request_id="req-sum00001", error_type="logic_gap",
          knowledge_points=[("CALC-LIMIT-EQUIV", "等价无穷小")])
    _save("dg_s2", request_id="req-sum00002", error_type="logic_gap",
          knowledge_points=[("CALC-LIMIT-EQUIV", "等价无穷小")])
    _save("dg_s3", request_id="req-sum00003", error_type="calculation_slip",
          knowledge_points=[("ALG-DETERMINANT", "行列式")])

    result = db.summary()
    assert result["total"] == 3
    assert result["error_type_distribution"] == {"logic_gap": 2, "calculation_slip": 1}
    # 出现 2 次的那个排第一
    assert result["top_knowledge_points"][0] == {"name": "等价无穷小", "count": 2}
    assert {"name": "行列式", "count": 1} in result["top_knowledge_points"]


def test_summary_excludes_correct_answers_from_error_distribution(fresh_db):
    """全对样本 error_type 为 null，不该出现在错因分布里（与报告「错因只统计判错题」同口径）。"""
    _save("dg_wrong", request_id="req-mix00001", error_type="misreading")
    _save("dg_right", request_id="req-mix00002", is_correct=True)

    result = db.summary()
    assert result["total"] == 2
    assert result["error_type_distribution"] == {"misreading": 1}
