"""SQLite 数据访问。用标准库 sqlite3，不为「存几十条错题」引入 ORM。

表结构变更请同步更新本文件的 DDL 与 README 的说明。
"""

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any, Iterator

from app.core.config import get_settings

_lock = threading.Lock()

DDL = """
CREATE TABLE IF NOT EXISTS diagnoses (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    diagnosis_id  TEXT    NOT NULL UNIQUE,
    request_id    TEXT    NOT NULL,
    question_text TEXT    NOT NULL,
    answer_text   TEXT    NOT NULL,
    is_correct    INTEGER NOT NULL,
    error_step_no INTEGER,
    error_type    TEXT,
    summary       TEXT    NOT NULL,
    payload_json  TEXT    NOT NULL,
    created_at    TEXT    NOT NULL,
    deleted_at    TEXT
);
CREATE INDEX IF NOT EXISTS idx_diagnoses_created ON diagnoses(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_diagnoses_request ON diagnoses(request_id);
"""


def _path() -> str:
    path = get_settings().sqlite_path
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    return path


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with _lock, connect() as conn:
        conn.executescript(DDL)


def save_diagnosis(payload: dict[str, Any], question_text: str, answer_text: str) -> None:
    verdict = payload["verdict"]
    with _lock, connect() as conn:
        conn.execute(
            """INSERT INTO diagnoses
               (diagnosis_id, request_id, question_text, answer_text, is_correct,
                error_step_no, error_type, summary, payload_json, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                payload["diagnosis_id"],
                payload["request_id"],
                question_text,
                answer_text,
                1 if verdict["is_correct"] else 0,
                verdict.get("error_step_no"),
                verdict.get("error_type"),
                verdict["summary"],
                json.dumps(payload, ensure_ascii=False),
                payload["meta"]["created_at"],
            ),
        )


def find_by_request_id(request_id: str, ttl_seconds: int) -> dict[str, Any] | None:
    """幂等：同一 request_id 在 TTL 内返回既有结果（契约 §1）。"""
    since = (datetime.now() - timedelta(seconds=ttl_seconds)).astimezone().isoformat(
        timespec="seconds"
    )
    with connect() as conn:
        row = conn.execute(
            """SELECT payload_json FROM diagnoses
               WHERE request_id = ? AND deleted_at IS NULL AND created_at >= ?
               ORDER BY id DESC LIMIT 1""",
            (request_id, since),
        ).fetchone()
    return json.loads(row["payload_json"]) if row else None


def list_diagnoses(page: int, page_size: int) -> tuple[list[dict[str, Any]], int]:
    offset = (page - 1) * page_size
    with connect() as conn:
        total = conn.execute(
            "SELECT COUNT(*) AS c FROM diagnoses WHERE deleted_at IS NULL"
        ).fetchone()["c"]
        rows = conn.execute(
            """SELECT diagnosis_id, question_text, error_type, is_correct, summary, created_at
               FROM diagnoses WHERE deleted_at IS NULL
               ORDER BY id DESC LIMIT ? OFFSET ?""",
            (page_size, offset),
        ).fetchall()
    items = [
        {
            "diagnosis_id": r["diagnosis_id"],
            "question_preview": r["question_text"][:80],
            "error_type": r["error_type"],
            "is_correct": bool(r["is_correct"]),
            "summary": r["summary"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]
    return items, total


def get_diagnosis(diagnosis_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT payload_json FROM diagnoses WHERE diagnosis_id = ? AND deleted_at IS NULL",
            (diagnosis_id,),
        ).fetchone()
    return json.loads(row["payload_json"]) if row else None


def soft_delete(diagnosis_id: str) -> bool:
    with _lock, connect() as conn:
        cur = conn.execute(
            "UPDATE diagnoses SET deleted_at = ? WHERE diagnosis_id = ? AND deleted_at IS NULL",
            (datetime.now().astimezone().isoformat(timespec="seconds"), diagnosis_id),
        )
    return cur.rowcount > 0


def summary() -> dict[str, Any]:
    with connect() as conn:
        total = conn.execute(
            "SELECT COUNT(*) AS c FROM diagnoses WHERE deleted_at IS NULL"
        ).fetchone()["c"]
        rows = conn.execute(
            """SELECT error_type, COUNT(*) AS c FROM diagnoses
               WHERE deleted_at IS NULL AND error_type IS NOT NULL
               GROUP BY error_type ORDER BY c DESC"""
        ).fetchall()
        payloads = conn.execute(
            "SELECT payload_json FROM diagnoses WHERE deleted_at IS NULL"
        ).fetchall()

    kp_counter: dict[str, int] = {}
    for p in payloads:
        for kp in json.loads(p["payload_json"]).get("knowledge_points", []):
            kp_counter[kp["name"]] = kp_counter.get(kp["name"], 0) + 1

    return {
        "total": total,
        "error_type_distribution": {r["error_type"]: r["c"] for r in rows},
        "top_knowledge_points": [
            {"name": k, "count": v}
            for k, v in sorted(kp_counter.items(), key=lambda kv: -kv[1])[:5]
        ],
    }
