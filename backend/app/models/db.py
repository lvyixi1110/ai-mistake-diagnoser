"""数据访问层：SQLite（标准库 `sqlite3`，零额外依赖）。

存储统一走 SQLite——单个文件 `data/app.db`，无需安装任何数据库服务。
所有查询只用 SQLite 方言。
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

# ---------- DDL ----------

_DDL = [
    """CREATE TABLE IF NOT EXISTS diagnoses (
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
    )""",
    "CREATE INDEX IF NOT EXISTS idx_diagnoses_created ON diagnoses(created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_diagnoses_request ON diagnoses(request_id)",
]


# ---------- 连接 ----------

@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    settings = get_settings()
    path = settings.sqlite_path
    if path != ":memory:":
        parent = os.path.dirname(os.path.abspath(path))
        if parent:
            os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with _lock, connect() as conn:
        cur = conn.cursor()
        for statement in _DDL:
            cur.execute(statement)


def _scalar(cur, sql: str, params: tuple = ()) -> Any:
    """取单值。"""
    row = cur.execute(sql, params).fetchone()
    return row[0] if row else None


# ---------- 业务查询 ----------

def save_diagnosis(payload: dict[str, Any], question_text: str, answer_text: str) -> None:
    verdict = payload["verdict"]
    params = (
        payload["diagnosis_id"],
        payload["request_id"],
        question_text,
        answer_text,
        bool(verdict["is_correct"]),
        verdict.get("error_step_no"),
        verdict.get("error_type"),
        verdict["summary"],
        json.dumps(payload, ensure_ascii=False),
        payload["meta"]["created_at"],
    )
    with _lock, connect() as conn:
        conn.cursor().execute(
            """INSERT INTO diagnoses
               (diagnosis_id, request_id, question_text, answer_text, is_correct,
                error_step_no, error_type, summary, payload_json, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            params,
        )


def find_by_request_id(request_id: str, ttl_seconds: int) -> dict[str, Any] | None:
    """幂等：同一 request_id 在 TTL 内返回既有结果（契约 §1）。"""
    since = (datetime.now() - timedelta(seconds=ttl_seconds)).astimezone().isoformat(
        timespec="seconds"
    )
    with connect() as conn:
        row = conn.cursor().execute(
            """SELECT payload_json FROM diagnoses
               WHERE request_id = ? AND deleted_at IS NULL AND created_at >= ?
               ORDER BY id DESC LIMIT 1""",
            (request_id, since),
        ).fetchone()
    return json.loads(row[0]) if row else None


def list_diagnoses(page: int, page_size: int) -> tuple[list[dict[str, Any]], int]:
    offset = (page - 1) * page_size
    with connect() as conn:
        cur = conn.cursor()
        total = _scalar(
            cur, "SELECT COUNT(*) FROM diagnoses WHERE deleted_at IS NULL"
        )
        rows = cur.execute(
            """SELECT diagnosis_id, question_text, error_type, is_correct, summary, created_at
               FROM diagnoses WHERE deleted_at IS NULL
               ORDER BY id DESC LIMIT ? OFFSET ?""",
            (page_size, offset),
        ).fetchall()

    items = [
        {
            "diagnosis_id": r[0],
            "question_preview": (r[1] or "")[:80],
            "error_type": r[2],
            "is_correct": bool(r[3]),
            "summary": r[4],
            "created_at": r[5],
        }
        for r in rows
    ]
    return items, int(total or 0)


def get_diagnosis(diagnosis_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.cursor().execute(
            "SELECT payload_json FROM diagnoses WHERE diagnosis_id = ? AND deleted_at IS NULL",
            (diagnosis_id,),
        ).fetchone()
    return json.loads(row[0]) if row else None


def soft_delete(diagnosis_id: str) -> bool:
    with _lock, connect() as conn:
        cur = conn.cursor()
        cur.execute(
            "UPDATE diagnoses SET deleted_at = ? WHERE diagnosis_id = ? AND deleted_at IS NULL",
            (
                datetime.now().astimezone().isoformat(timespec="seconds"),
                diagnosis_id,
            ),
        )
        return cur.rowcount > 0


def summary() -> dict[str, Any]:
    with connect() as conn:
        cur = conn.cursor()
        total = _scalar(
            cur, "SELECT COUNT(*) FROM diagnoses WHERE deleted_at IS NULL"
        )
        rows = cur.execute(
            """SELECT error_type, COUNT(*) FROM diagnoses
               WHERE deleted_at IS NULL AND error_type IS NOT NULL
               GROUP BY error_type ORDER BY COUNT(*) DESC"""
        ).fetchall()
        payloads = cur.execute(
            "SELECT payload_json FROM diagnoses WHERE deleted_at IS NULL"
        ).fetchall()

    kp_counter: dict[str, int] = {}
    for (raw,) in payloads:
        for kp in json.loads(raw).get("knowledge_points", []):
            kp_counter[kp["name"]] = kp_counter.get(kp["name"], 0) + 1

    return {
        "total": int(total or 0),
        "error_type_distribution": {r[0]: int(r[1]) for r in rows},
        "top_knowledge_points": [
            {"name": k, "count": v}
            for k, v in sorted(kp_counter.items(), key=lambda kv: -kv[1])[:5]
        ],
    }
